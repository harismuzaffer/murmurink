//! browser/harakat for native programs: build.py puts its network.rs beside this file. Texts, letters and marks stay in
//! JavaScript (web/engine/vowels.js); here are only numbers.

mod network;

pub use network::Network;

/// Every character has a number below this one.
pub const CHARACTERS: u8 = 175;
