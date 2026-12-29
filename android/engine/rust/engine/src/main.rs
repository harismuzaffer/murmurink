//! The engine as a normal program for tests: `khatt-engine MODELS`, where MODELS is a folder, or a table as in files.rs.
//! Each line on standard input is a message, each line on standard output an answer. An ArrayBuffer of the page is a line
//! "bytes " with base64 after it.

use khatt_engine::{Engine, Files, from_base64};
use std::io::{BufRead, Write, stdin, stdout};

fn main() {
    let models = std::env::args().nth(1).and_then(|text| Files::parse(&text)).expect("the models");
    let engine = Engine::new(models, |answer| {
        let mut out = stdout().lock();
        // The reader may be gone already at the end of a test.
        let _ = writeln!(out, "{answer}").and_then(|()| out.flush());
    });
    for line in stdin().lock().split(b'\n') {
        let line = String::from_utf8_lossy(&line.expect("standard input")).into_owned();
        match line.strip_prefix("bytes ").and_then(|data| from_base64(data)) {
            Some(bytes) => engine.sound(&bytes), // as an ArrayBuffer of the page
            None => engine.message(&line),
        }
    }
    engine.finish();
}
