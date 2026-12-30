//! TinyASR for the browser: its C interface (include/tinyasr.h), plus loading, memory that JavaScript can fill and a clock.
//! follow.rs adds recordings that follow the speaker into another language.
//!
//! Follows web/wasm/src/lib.rs of TinyASR (GPL-3.0-or-later).
#![allow(unsafe_code)]

use std::alloc::{Layout, alloc, dealloc};
use std::sync::{Arc, Mutex};

mod follow;
mod speech;
// build.py takes these three from the engine of the Android app, so that the rules exist once.
mod following;
#[allow(dead_code)] // the browser needs only a part of it
mod messages;
mod reading;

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
        Ok(models) => Arc::into_raw(Arc::new(models)).cast_mut(), // follow.rs shares it
        Err(reason) => failed(reason),
    }
}

/// Keeps the reason for `khatt_error`.
fn failed<T>(reason: &str) -> *mut T {
    *ERROR.lock().unwrap() = format!("{reason}\0");
    std::ptr::null_mut()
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
    seconds()
}

fn seconds() -> f64 {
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

    /// Runs task(0), task(1)... on all threads, for models that no pointer from JavaScript leads to.
    pub fn share(count: usize, task: &(dyn Fn(usize) + Sync)) {
        unsafe extern "C" fn run(context: *mut c_void, number: usize) {
            // SAFETY: `context` is the `&task` below, which lives until `share_out` returns.
            let task = unsafe { &*(context as *const &(dyn Fn(usize) + Sync)) };
            task(number);
        }
        // SAFETY: `share_out` runs every share before it returns.
        unsafe { share_out(count, run as Task as usize, &raw const task as *mut c_void) }
    }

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
