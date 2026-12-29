//! Messages to and from the page.

use serde_json::{Value, json};
use std::any::Any;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::sync::Arc;

/// Why something did not work: a code for the page, and words for the log.
#[derive(Debug)]
pub struct Problem {
    pub code: &'static str,
    pub reason: String,
    pub page: Option<usize>, // of a photo, counted from 1
}

impl Problem {
    pub fn new(code: &'static str, reason: impl Into<String>) -> Problem {
        Problem { code, reason: reason.into(), page: None }
    }

    /// The message itself is wrong.
    pub fn bad(reason: impl Into<String>) -> Problem {
        Problem::new("bad_request", reason)
    }
}

/// Sends answers to the page, from any thread.
#[derive(Clone)]
pub struct Reply(Arc<dyn Fn(String) + Send + Sync>);

impl Reply {
    pub fn new(send: impl Fn(String) + Send + Sync + 'static) -> Reply {
        Reply(Arc::new(send))
    }

    pub fn send(&self, message: Value) {
        (self.0)(message.to_string());
    }

    /// The answer to a call.
    pub fn done(&self, call: Option<u64>, result: Value) {
        self.send(json!({ "type": "done", "call": call, "result": result }));
    }
}

pub fn failed(call: Option<u64>, problem: &Problem) -> Value {
    json!({ "type": "failed", "call": call, "code": problem.code, "reason": problem.reason, "page": problem.page })
}

/// The number by which the page knows the answer to a question.
pub fn call_of(message: &Value) -> Option<u64> {
    message.get("call")?.as_u64()
}

pub fn text_of<'a>(message: &'a Value, name: &str) -> Result<&'a str, Problem> {
    message.get(name).and_then(Value::as_str).ok_or_else(|| Problem::bad(format!("{name:?} must be a text")))
}

pub fn count_of(message: &Value, name: &str) -> Result<u64, Problem> {
    message.get(name).and_then(Value::as_u64).ok_or_else(|| Problem::bad(format!("{name:?} must be a whole number")))
}

/// A list of texts; a missing one is empty.
pub fn texts_of(message: &Value, name: &str) -> Result<Vec<String>, Problem> {
    let Some(list) = message.get(name) else { return Ok(Vec::new()) };
    let texts = list.as_array().and_then(|list| list.iter().map(|text| text.as_str().map(str::to_owned)).collect());
    texts.ok_or_else(|| Problem::bad(format!("{name:?} must be a list of texts")))
}

/// Runs a piece of work. A panic in it becomes a Problem, so that the app lives on.
pub fn guarded<T>(work: impl FnOnce() -> Result<T, Problem>) -> Result<T, Problem> {
    catch_unwind(AssertUnwindSafe(work)).unwrap_or_else(|panic| Err(Problem::new("engine_broken", words_of(&*panic))))
}

/// The words of a panic may quote what somebody said, so the engine that people get does not repeat them.
fn words_of(panic: &(dyn Any + Send)) -> String {
    if !cfg!(debug_assertions) {
        return "panic".into();
    }
    let text = panic.downcast_ref::<&str>().map(|text| text.to_string());
    text.or_else(|| panic.downcast_ref::<String>().cloned()).unwrap_or_else(|| "panic".into())
}
