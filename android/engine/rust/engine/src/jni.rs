//! The functions of kotlin/xyz/murmurink/engine/NativeEngine.kt. Texts go both ways as UTF-8 bytes, because Java's own form
//! of UTF-8 differs. Answers are fetched by a thread of Kotlin's (`next`), so that no thread of ours must know Java.
#![allow(unsafe_code)]

use crate::{Engine, Files};
use std::ffi::c_void;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::ptr::null_mut;
use std::sync::Mutex;
use std::sync::mpsc::{Receiver, Sender, channel};

/// Java's table of functions. Only four are needed; their places are fixed by the JNI specification, chapter 4.
type Env = *const *const [*const c_void; 229];
type Object = *mut c_void;

const GET_ARRAY_LENGTH: usize = 171;
const NEW_BYTE_ARRAY: usize = 176;
const GET_BYTE_ARRAY_REGION: usize = 200;
const SET_BYTE_ARRAY_REGION: usize = 208;

/// What Kotlin holds as a number, from `open` to `free`.
struct Handle {
    engine: Mutex<Option<Engine>>,
    end: Sender<Option<String>>,
    answers: Mutex<Receiver<Option<String>>>, // None: closed
}

/// # Safety: called by Java with its own environment and byte array.
unsafe fn bytes_of(env: Env, array: Object) -> Vec<u8> {
    unsafe {
        let table = &**env;
        let length: extern "system" fn(Env, Object) -> i32 = std::mem::transmute(table[GET_ARRAY_LENGTH]);
        let copy: extern "system" fn(Env, Object, i32, i32, *mut u8) = std::mem::transmute(table[GET_BYTE_ARRAY_REGION]);
        let count = length(env, array).max(0);
        let mut bytes = vec![0; count as usize];
        copy(env, array, 0, count, bytes.as_mut_ptr());
        bytes
    }
}

/// Null if Java has no memory left; it then throws by itself.
///
/// # Safety: called by Java with its own environment.
unsafe fn array_of(env: Env, bytes: &[u8]) -> Object {
    unsafe {
        let table = &**env;
        let new: extern "system" fn(Env, i32) -> Object = std::mem::transmute(table[NEW_BYTE_ARRAY]);
        let copy: extern "system" fn(Env, Object, i32, i32, *const u8) = std::mem::transmute(table[SET_BYTE_ARRAY_REGION]);
        let array = new(env, bytes.len() as i32);
        if !array.is_null() {
            copy(env, array, 0, bytes.len() as i32, bytes.as_ptr());
        }
        array
    }
}

/// A panic must not reach Java: that would end the app.
fn safely<T>(otherwise: T, work: impl FnOnce() -> T) -> T {
    catch_unwind(AssertUnwindSafe(work)).unwrap_or(otherwise)
}

/// Gives the engine to `work`, unless it is closed.
fn with_engine(handle: &Handle, work: impl FnOnce(&Engine)) {
    if let Some(engine) = &*handle.engine.lock().unwrap_or_else(|error| error.into_inner()) {
        work(engine);
    }
}

/// The number of a new engine, or 0.
///
/// # Safety: called by Java.
#[unsafe(no_mangle)]
pub unsafe extern "system" fn Java_xyz_murmurink_engine_NativeEngine_open(env: Env, _class: Object, models: Object) -> i64 {
    safely(0, || {
        let models = unsafe { bytes_of(env, models) };
        let Some(models) = std::str::from_utf8(&models).ok().and_then(Files::parse) else { return 0 };
        let (end, answers) = channel();
        let answer = end.clone();
        let engine = Engine::new(models, move |text| {
            let _ = answer.send(Some(text)); // nobody listens any more after `free`
        });
        Box::into_raw(Box::new(Handle { engine: Mutex::new(Some(engine)), end, answers: Mutex::new(answers) })) as i64
    })
}

/// # Safety: `handle` came from `open` and was not freed.
#[unsafe(no_mangle)]
pub unsafe extern "system" fn Java_xyz_murmurink_engine_NativeEngine_message(env: Env, _class: Object, handle: &Handle, json: Object) {
    safely((), || {
        let json = String::from_utf8_lossy(&unsafe { bytes_of(env, json) }).into_owned();
        with_engine(handle, |engine| engine.message(&json));
    })
}

/// # Safety: as `message`.
#[unsafe(no_mangle)]
pub unsafe extern "system" fn Java_xyz_murmurink_engine_NativeEngine_sound(env: Env, _class: Object, handle: &Handle, bytes: Object) {
    safely((), || {
        let bytes = unsafe { bytes_of(env, bytes) };
        with_engine(handle, |engine| engine.sound(&bytes));
    })
}

/// Waits for the next answer. Null once the engine is closed.
///
/// # Safety: as `message`.
#[unsafe(no_mangle)]
pub unsafe extern "system" fn Java_xyz_murmurink_engine_NativeEngine_next(env: Env, _class: Object, handle: &Handle) -> Object {
    safely(null_mut(), || {
        let answer = handle.answers.lock().unwrap_or_else(|error| error.into_inner()).recv();
        match answer {
            Ok(Some(text)) => unsafe { array_of(env, text.as_bytes()) },
            _ => null_mut(),
        }
    })
}

/// Ends the engine; its threads finish what they are doing. `next` gives null from then on.
///
/// # Safety: as `message`.
#[unsafe(no_mangle)]
pub unsafe extern "system" fn Java_xyz_murmurink_engine_NativeEngine_end(_env: Env, _class: Object, handle: &Handle) {
    safely((), || {
        drop(handle.engine.lock().unwrap_or_else(|error| error.into_inner()).take());
        let _ = handle.end.send(None);
    })
}

/// # Safety: `handle` came from `open`, and is not used any more.
#[unsafe(no_mangle)]
pub unsafe extern "system" fn Java_xyz_murmurink_engine_NativeEngine_free(_env: Env, _class: Object, handle: i64) {
    safely((), || drop(unsafe { Box::from_raw(handle as *mut Handle) }))
}
