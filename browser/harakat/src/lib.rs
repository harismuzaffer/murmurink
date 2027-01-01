//! The network that chooses the harakat: murmurink/harakat/network.py step by step, for the browser. The weights are Ichkil 0.3
//! by Maaouia BenHamed (MIT). Texts, letters and marks stay in JavaScript (web/engine/vowels.js); here are only numbers.
//!
//! Tables are flat lists, row after row. There is one row per character of the text.
#![allow(unsafe_code)]

mod network;

use network::Network;
use std::alloc::{Layout, alloc, dealloc};

fn layout(size: usize) -> Layout {
    Layout::from_size_align(size.max(1), 16).unwrap()
}

/// Memory for JavaScript to write into.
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

/// Load the weights, which browser/build.py stored as 16-bit floats. Returns null if their number is wrong.
///
/// # Safety: `weights` points to `count` numbers.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn harakat_load(weights: *const u16, count: usize) -> *mut Network {
    match Network::new(unsafe { std::slice::from_raw_parts(weights, count) }) {
        Some(network) => Box::into_raw(Box::new(network)),
        None => std::ptr::null_mut(),
    }
}

/// Replace the number of each character by the number of its marks.
///
/// # Safety: `network` came from `harakat_load`, and `characters` points to `count` numbers.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn harakat_marks(network: *const Network, characters: *mut u8, count: usize) {
    let characters = unsafe { std::slice::from_raw_parts_mut(characters, count) };
    let marks = unsafe { &*network }.marks(characters);
    characters.copy_from_slice(&marks);
}
