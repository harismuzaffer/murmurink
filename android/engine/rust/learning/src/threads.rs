//! Shares work between threads, and lets another thread stop the learning in the middle of it.

use std::cell::RefCell;
use std::panic::resume_unwind;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};

/// What the learning ends with when it is stopped: it leaves all functions at once, like a panic, but silently.
pub struct Stopped;

struct Setting {
    threads: usize,
    stop: Arc<AtomicBool>,
}

thread_local! {
    static SETTING: RefCell<Option<Setting>> = const { RefCell::new(None) };
}

/// Runs `body` on up to this many threads. When `stop` becomes true, it unwinds with `Stopped`.
pub fn with_threads<T>(threads: usize, stop: Arc<AtomicBool>, body: impl FnOnce() -> T) -> T {
    SETTING.set(Some(Setting { threads, stop }));
    body()
}

/// Ends the learning here if it must stop. For long steps that share out nothing.
pub fn leave_if_stopped() {
    if SETTING.with_borrow(|setting| setting.as_ref().is_some_and(|setting| setting.stop.load(Ordering::Relaxed))) {
        resume_unwind(Box::new(Stopped));
    }
}

/// Do `work` for each number below `count`, in any order, perhaps at the same time.
pub fn for_each(count: usize, work: &(dyn Fn(usize) + Sync)) {
    leave_if_stopped();
    let threads = SETTING.with_borrow(|setting| setting.as_ref().map_or(1, |setting| setting.threads.min(count)));
    if threads < 2 {
        return (0..count).for_each(work);
    }
    let next = AtomicUsize::new(0);
    let take = || {
        loop {
            let number = next.fetch_add(1, Ordering::Relaxed);
            if number >= count {
                return;
            }
            work(number);
        }
    };
    // New threads each time: that takes far less time than the matrix products that are shared out here.
    std::thread::scope(|scope| {
        for _ in 1..threads {
            // Without another thread this one does it all.
            let _ = std::thread::Builder::new().name("khatt-learning".into()).spawn_scoped(scope, take);
        }
        take();
    });
}
