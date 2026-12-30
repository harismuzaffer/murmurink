//! For JavaScript: a recording that follows the speaker into another language. The answers are texts in the memory, which end
//! with a zero and are valid until the next call. Null means that it failed; `khatt_error` says why.

use crate::following::Follower;
use crate::messages::{Problem, text_of};
use crate::reading::{Manner, pace_of};
use crate::speech::Shelf;
use serde_json::{Value, json};
use std::ptr::null;
use std::slice::from_raw_parts;
use std::sync::Arc;
use tinyasr::Models;

/// One recording. It borrows the shelf from JavaScript, which keeps it.
pub struct Following {
    shelf: *mut Shelf,
    follower: Follower,
    answer: String,
}

/// The place for all models that are used beside `pack`, which `khatt_load` gave. `threads`: the helpers and this one.
///
/// # Safety: `pack` came from `khatt_load`, and `language` points to `size` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_shelf(pack: *const Models, language: *const u8, size: usize, threads: usize) -> *mut Shelf {
    // SAFETY: `khatt_load` made the pointer from an Arc, and JavaScript keeps its own share.
    let pack = unsafe {
        Arc::increment_strong_count(pack);
        Arc::from_raw(pack)
    };
    let language = String::from_utf8_lossy(unsafe { from_raw_parts(language, size) });
    Box::into_raw(Box::new(Shelf::new(&language, pack, threads)))
}

/// Begins a recording. The message has `language`, `expected`, `others` and `pace`, as that of the Android app.
///
/// # Safety: `shelf` came from `khatt_shelf`, and `message` points to `size` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_follow(shelf: *mut Shelf, message: *const u8, size: usize) -> *mut Following {
    let begin = || {
        let message = unsafe { parse(message, size) }?;
        let manner = Manner::of(&message, Some(crate::seconds))?;
        let follower = Follower::new(text_of(&message, "language")?, manner, unsafe { &mut *shelf })?;
        Ok(Following { shelf, follower, answer: String::new() })
    };
    match begin() {
        Ok(following) => Box::into_raw(Box::new(following)),
        Err(problem) => failed(&problem),
    }
}

/// Takes `count` samples; answers { events, hold }.
///
/// # Safety: `following` came from `khatt_follow`, as in all functions below, and `sound` points to `count` samples.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_follow_push(following: *mut Following, sound: *const f32, count: usize) -> *const u8 {
    let (following, sound) = unsafe { (&mut *following, from_raw_parts(sound, count)) };
    let events = following.follower.push(sound, unsafe { &mut *following.shelf });
    following.tell(events)
}

/// # Safety: as above.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_follow_finish(following: *mut Following) -> *const u8 {
    let following = unsafe { &mut *following };
    let events = following.follower.finish(unsafe { &mut *following.shelf });
    following.tell(events)
}

/// The message has `pace`.
///
/// # Safety: as above; `message` points to `size` bytes.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_follow_pace(following: *mut Following, message: *const u8, size: usize) -> u32 {
    match unsafe { parse(message, size) }.and_then(|message| pace_of(&message)) {
        Ok(pace) => unsafe { &mut *following }.follower.set_pace(pace),
        Err(problem) => return failed::<u8>(&problem) as u32,
    }
    1
}

/// How often the open words have been read again.
///
/// # Safety: as above.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_follow_readings(following: *const Following) -> u32 {
    unsafe { &*following }.follower.readings()
}

/// # Safety: as above; it is not used again.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_follow_free(following: *mut Following) {
    drop(unsafe { Box::from_raw(following) });
}

impl Following {
    fn tell(&mut self, events: Result<Vec<Value>, Problem>) -> *const u8 {
        match events {
            Ok(events) => {
                self.answer = format!("{}\0", json!({ "events": events, "hold": self.follower.hold() }));
                self.answer.as_ptr()
            }
            Err(problem) => {
                failed::<u8>(&problem);
                null()
            }
        }
    }
}

/// # Safety: `text` points to `size` bytes.
unsafe fn parse(text: *const u8, size: usize) -> Result<Value, Problem> {
    serde_json::from_slice(unsafe { from_raw_parts(text, size) }).map_err(|error| Problem::bad(error.to_string()))
}

fn failed<T>(problem: &Problem) -> *mut T {
    crate::failed(&format!("{}: {}", problem.code, problem.reason))
}
