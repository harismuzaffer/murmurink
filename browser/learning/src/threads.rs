//! Shares work between threads, if the page has any. Without them, everything runs one after the other.

/// For long steps that share out nothing: a native program stops here if it must. The browser just ends the worker.
pub fn leave_if_stopped() {}

/// Do `work` for each number below `count`, in any order, perhaps at the same time.
#[cfg(not(target_feature = "atomics"))]
pub fn for_each(count: usize, work: &(dyn Fn(usize) + Sync)) {
    (0..count).for_each(work);
}

#[cfg(target_feature = "atomics")]
mod shared {
    /// What a helper thread needs to join in.
    #[repr(C)]
    pub struct Job<'a>(pub &'a (dyn Fn(usize) + Sync));

    #[link(wasm_import_module = "env")]
    unsafe extern "C" {
        /// JavaScript lets every thread call `learning_share` until all shares are done, then returns.
        fn share_out(count: usize, job: *const Job);
    }

    /// Do `work` for each number below `count`, in any order, perhaps at the same time.
    pub fn for_each(count: usize, work: &(dyn Fn(usize) + Sync)) {
        if count < 2 {
            return (0..count).for_each(work);
        }
        unsafe { share_out(count, &Job(work)) }
    }

    /// # Safety: `job` came from `share_out`, which has not returned yet.
    #[unsafe(no_mangle)]
    pub unsafe extern "C" fn learning_share(job: *const Job, number: usize) {
        (unsafe { &*job }.0)(number)
    }
}

#[cfg(target_feature = "atomics")]
pub use shared::for_each;
