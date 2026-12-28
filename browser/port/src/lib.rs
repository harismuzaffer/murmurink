//! TinyASR for the browser: its C interface (include/tinyasr.h), plus loading, memory that JavaScript can fill and a clock.
//!
//! Follows web/wasm/src/lib.rs of TinyASR (GPL-3.0-or-later), without the parts for threads and language detection.
#![allow(unsafe_code)]

use std::alloc::{Layout, alloc, dealloc};
use std::sync::Mutex;

pub use tinyasr; // keeps its exported functions in the module

/// Why the last loading failed, for `khatt_error`. Ends with a zero.
static ERROR: Mutex<String> = Mutex::new(String::new());

/// 16 bytes suit audio samples and model files alike.
fn layout(size: usize) -> Layout {
    Layout::from_size_align(size.max(1), 16).unwrap()
}

/// Memory for JavaScript to write into: audio, a model file or a text that ends with a zero.
#[unsafe(no_mangle)]
pub extern "C" fn khatt_alloc(size: usize) -> *mut u8 {
    // SAFETY: the layout is never empty.
    unsafe { alloc(layout(size)) }
}

/// # Safety: `memory` came from `khatt_alloc(size)`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_free(memory: *mut u8, size: usize) {
    unsafe { dealloc(memory, layout(size)) }
}

/// Load the pack, which TinyASR reads piece by piece through `env.read_pack`, and the voice detection from memory.
/// Returns null on failure; `khatt_error` says why.
///
/// # Safety: `vad` points to `size` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_load(vad: *const u8, size: usize) -> *mut tinyasr::Models {
    match tinyasr::Models::load_from_host(unsafe { std::slice::from_raw_parts(vad, size) }) {
        Ok(models) => Box::into_raw(Box::new(models)),
        Err(reason) => {
            *ERROR.lock().unwrap() = format!("{reason}\0");
            std::ptr::null_mut()
        }
    }
}

/// The reason of the last failure, valid until the next one.
#[unsafe(no_mangle)]
pub extern "C" fn khatt_error() -> *const u8 {
    ERROR.lock().unwrap().as_ptr()
}

#[link(wasm_import_module = "env")]
unsafe extern "C" {
    /// Seconds from a steady clock. WebAssembly has none of its own.
    fn now() -> f64;
}

extern "C" fn clock() -> f64 {
    // SAFETY: a JavaScript function without arguments.
    unsafe { now() }
}

/// The clock for `tinyasr_session_new`: it wants a function pointer, which JavaScript cannot make.
#[unsafe(no_mangle)]
pub extern "C" fn khatt_clock() -> extern "C" fn() -> f64 {
    clock
}

/// Several threads, in the build with atomics only. Each helper is a worker of the page that runs this module on the
/// same memory. TinyASR hands the shares of its bigger steps to `env.share_out`, which returns when all are done.
#[cfg(target_feature = "atomics")]
mod threads {
    use core::ffi::c_void;

    /// One share of a step, as in tinyasr.h: task(context, number).
    type Task = unsafe extern "C" fn(*mut c_void, usize);

    #[link(wasm_import_module = "env")]
    unsafe extern "C" {
        fn share_out(count: usize, task: usize, context: *mut c_void);
    }

    unsafe extern "C" fn parallel_for(_user: *mut c_void, count: usize, task: Task, context: *mut c_void) {
        // SAFETY: `share_out` runs every share, and returns only when none needs `context` any more.
        unsafe { share_out(count, task as usize, context) }
    }

    /// For `tinyasr_set_parallel_for`, which wants a function pointer.
    #[unsafe(no_mangle)]
    pub extern "C" fn khatt_parallel_for() -> unsafe extern "C" fn(*mut c_void, usize, Task, *mut c_void) {
        parallel_for
    }

    /// Runs one share, on whichever thread calls it.
    ///
    /// # Safety: `task` and `context` are those of a `share_out` that has not returned yet.
    #[unsafe(no_mangle)]
    pub unsafe extern "C" fn khatt_run_share(task: usize, context: *mut c_void, number: usize) {
        unsafe { core::mem::transmute::<usize, Task>(task)(context, number) }
    }
}
