//! Which cores compute speech. A step of the recogniser that is shared out waits for its last piece, so a helper on one of
//! a phone's slow cores makes several threads no faster than one. docs/tickets/A1.md has the measurements.

use std::ffi::{c_int, c_ulong};

const MOST_CORES: usize = 1024; // as cpu_set_t
const BITS: usize = c_ulong::BITS as usize;

unsafe extern "C" {
    fn sched_setaffinity(thread: c_int, size: usize, cores: *const c_ulong) -> c_int;
    fn sched_getaffinity(thread: c_int, size: usize, cores: *mut c_ulong) -> c_int;
}

/// Keeps this thread, and those that it will start, off the slowest cores. Gives the number of threads worth using.
/// Android can undo this, and allows fewer cores to an app that is not on the screen: so ask again for each recording.
pub fn choose() -> usize {
    choose_among(&speeds())
}

fn choose_among(speeds: &[(usize, u64)]) -> usize {
    let fast = faster(speeds);
    if fast.is_empty() {
        return 1;
    }
    if keep_to(&fast) && allowed().len() >= 2 {
        return 2;
    }
    let all: Vec<usize> = speeds.iter().map(|(core, _)| *core).collect();
    keep_to(&all); // a single thread needs no certain core; if this is refused, nothing changes
    1
}

/// The cores on which this thread may run now.
pub fn allowed() -> Vec<usize> {
    let mut set = [0; MOST_CORES / BITS];
    // SAFETY: the size is that of `set`, which the call fills. 0 is this thread.
    if unsafe { sched_getaffinity(0, size_of_val(&set), set.as_mut_ptr()) } < 0 {
        return Vec::new();
    }
    (0..MOST_CORES).filter(|core| set[core / BITS] & (1 << (core % BITS)) != 0).collect()
}

/// Cores with their highest speeds; empty if the system does not say.
fn speeds() -> Vec<(usize, u64)> {
    let speed = |core| std::fs::read_to_string(format!("/sys/devices/system/cpu/cpu{core}/cpufreq/cpuinfo_max_freq")).ok()?.trim().parse().ok();
    (0..MOST_CORES).map_while(|core| Some((core, speed(core)?))).collect()
}

/// All cores but the slowest kind; none if there is only one kind.
fn faster(speeds: &[(usize, u64)]) -> Vec<usize> {
    let slowest = speeds.iter().map(|(_, speed)| *speed).min().unwrap_or(0);
    speeds.iter().filter(|(_, speed)| *speed > slowest).map(|(core, _)| *core).collect()
}

/// False if the system refuses. It may also leave out some of them.
fn keep_to(cores: &[usize]) -> bool {
    let mut set = [0; MOST_CORES / BITS];
    for core in cores {
        set[core / BITS] |= 1 << (core % BITS);
    }
    // SAFETY: the size is that of `set`, which the call only reads. 0 is this thread.
    unsafe { sched_setaffinity(0, size_of_val(&set), set.as_ptr()) == 0 }
}

#[cfg(test)]
mod tests {
    use super::{allowed, choose_among, faster, keep_to};

    #[test]
    fn leaves_out_the_slowest_kind() {
        let phone = [1704, 1704, 1704, 1704, 2367, 2367, 2367, 2367, 2914];
        let numbered: Vec<_> = phone.into_iter().enumerate().collect();
        assert_eq!(faster(&numbered), [4, 5, 6, 7, 8]);
        assert!(faster(&numbered[..4]).is_empty());
        assert!(faster(&[]).is_empty());
    }

    #[test]
    fn threads_stay_on_the_chosen_cores() {
        std::thread::spawn(move || {
            assert!(keep_to(&[1]));
            assert_eq!(allowed(), [1]);
            assert_eq!(std::thread::spawn(allowed).join().unwrap(), [1]); // helpers too
            assert!(!keep_to(&[1000])); // no such core: nothing changes
            assert_eq!(allowed(), [1]);
        }).join().unwrap();
    }

    /// Needs a computer with four cores.
    #[test]
    fn each_choice_is_made_anew() {
        std::thread::spawn(|| {
            let phone = [(0, 1704), (1, 1704), (2, 2367), (3, 2914)];
            assert!(keep_to(&[0])); // as if Android had changed it
            assert_eq!((choose_among(&phone), allowed()), (2, vec![2, 3]));
            let hidden = [(0, 1704), (1, 1704), (2, 2367), (1000, 2914)]; // only one fast core may be used
            assert_eq!((choose_among(&hidden), allowed()), (1, vec![0, 1, 2]));
            let refused = [(0, 1704), (1, 1704), (1000, 2914), (1001, 2914)];
            assert_eq!((choose_among(&refused), allowed()), (1, vec![0, 1]));
            assert_eq!((choose_among(&phone), allowed()), (2, vec![2, 3])); // and one refusal is not for ever
        }).join().unwrap();
    }
}
