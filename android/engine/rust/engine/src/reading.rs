//! Reads sound in one language, and what a message says about how. browser/build.py builds this file, following.rs and
//! messages.rs into the program for the browser too.

use crate::messages::{Problem, text_of, texts_of};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::sync::Arc;
use tinyasr::{Event, Models, Options, Pace, SAMPLE_RATE, Session, Word};

const EXPECTED_BONUS: f32 = 1.25; // as in murmurink/speech/tinyasr.py; the measurements are in docs/tickets/S3.md

/// How a recording is read, in whichever language.
pub struct Manner {
    /// By language: phrases that are likely to be said.
    pub expected: HashMap<String, Vec<String>>,
    pub pace: Option<Pace>,
    pub clock: Option<fn() -> f64>, // seconds; None for that of the computer
}

impl Manner {
    /// What a start message says: a language, what is expected in it and, in `others`, the same for further languages.
    pub fn of(message: &Value, clock: Option<fn() -> f64>) -> Result<Manner, Problem> {
        let language = text_of(message, "language")?;
        let pace = message.get("pace").map(|_| pace_of(message)).transpose()?;
        let mut expected = HashMap::from([(language.to_owned(), texts_of(message, "expected")?)]);
        if let Some(others) = message.get("others") {
            let names = others.as_object().ok_or_else(|| Problem::bad("\"others\" must be an object"))?.keys();
            for other in names.filter(|other| *other != language) {
                expected.insert(other.clone(), texts_of(others, other)?);
            }
        }
        Ok(Manner { expected, pace, clock })
    }
}

/// Reads sound in one language.
pub struct Reader {
    pub session: Session<'static>,
    _pack: Arc<Models>, // after the session, which uses it: fields are dropped in this order
}

impl Reader {
    pub fn begin(pack: Arc<Models>, language: &str, manner: &Manner) -> Result<Reader, Problem> {
        // SAFETY: only the lifetime is changed. The Reader keeps the pack alive, and its session is dropped first.
        let lent: &'static Models = unsafe { &*Arc::as_ptr(&pack) };
        let clock = manner.clock.map(|clock| Box::new(clock) as Box<dyn Fn() -> f64>);
        let mut session = Session::new(lent, language, Options { clock, ..Options::default() })
            .map_err(|reason| Problem::new("speech_failed", reason))?;
        if let Some(pace) = manner.pace {
            session.set_pace(pace);
        }
        if let Some(expected) = manner.expected.get(language).filter(|expected| !expected.is_empty()) {
            let expected: Vec<&str> = expected.iter().map(String::as_str).collect();
            session.set_context_phrases(&expected, EXPECTED_BONUS);
        }
        Ok(Reader { session, _pack: pack })
    }

    pub fn push(&mut self, sound: &[f32]) -> Vec<Value> {
        self.session.push(sound).iter().map(as_json).collect()
    }

    pub fn finish(&mut self) -> Vec<Value> {
        self.session.finish().iter().map(as_json).collect()
    }
}

/// The same form as `events_json` in TinyASR's ffi.rs, which the browser gets.
fn as_json(event: &Event) -> Value {
    let words = |words: &[Word]| -> Value { words.iter().map(|word| json!({ "text": word.text, "start": rounded(word.start), "end": rounded(word.end) })).collect() };
    match event {
        Event::Commit(all) => json!({ "type": "commit", "words": words(all) }),
        Event::Replace(all) => json!({ "type": "replace", "words": words(all) }),
        Event::Partial { open, tail } => json!({ "type": "partial", "open": words(open), "tail": words(tail) }),
        Event::Eou { at, p } => json!({ "type": "eou", "at": rounded(*at), "p": p }),
    }
}

/// Hundredths of a second.
fn rounded(seconds: f32) -> f64 {
    let hundredths = (seconds.abs() as f64 * 100.0 + 0.5).floor() / 100.0;
    if seconds < 0.0 { -hundredths } else { hundredths }
}

/// The values of web/engine/pace.js, in seconds but `rest`. As `tinyasr_session_set_pace` in browser/browser.patch.
pub fn pace_of(message: &Value) -> Result<Pace, Problem> {
    const FRAME: i64 = SAMPLE_RATE as i64 / 25; // whole frames, because the kept audio is cut at them
    let number = |name: &str| {
        let value = message.get("pace").and_then(|pace| pace.get(name)).and_then(Value::as_f64);
        value.filter(|value| (0.0..=60.0).contains(value)).ok_or_else(|| Problem::bad(format!("the pace has no valid {name:?}")))
    };
    let samples = |name: &str| Ok::<i64, Problem>((number(name)? * 25.0).round() as i64 * FRAME);
    Ok(Pace {
        context: samples("context")?, cap: samples("cap")?, refresh: samples("refresh")?, rest: number("rest")?,
        short: samples("short")?, whole: samples("whole")?, turn: samples("turn")?, chunk: samples("chunk")?,
        peek: samples("peek")?, peek_step: samples("peekStep")?, may_skip_stream: false, // as in tinyasr.js
    })
}
