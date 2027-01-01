//! Murmurink's engine for Android: speech, harakat and learning behind text messages. android/engine/README.md lists them.
//!
//! Which words are shown, when they settle and when harakat are added is decided in JavaScript (web/engine/), once for
//! the browser and for this engine. Here is only what takes computing time.

mod base64;
pub mod cores;
mod files;
mod following;
mod jni;
mod learning;
mod log;
mod marks;
mod memory;
mod messages;
mod reading;
mod speech;

pub use files::Files;
use learning::Learner;
use messages::{Problem, Reply, call_of, failed, text_of};
use serde_json::Value;
use std::sync::Mutex;

/// Everything that runs behind one page.
pub struct Engine {
    reply: Reply,
    speech: speech::Thread,
    marks: marks::Thread,
    inbox: Mutex<Inbox>,
}

/// What needs the order in which things arrive.
struct Inbox {
    learner: Learner,
    are_rows_next: bool, // the next bytes belong to a photo, not to a recording
}

impl Engine {
    /// `models` are the files that build.py makes. `reply` is called from several threads.
    pub fn new(models: Files, reply: impl Fn(String) + Send + Sync + 'static) -> Engine {
        let reply = Reply::new(reply);
        Engine {
            speech: speech::Thread::start(models.clone(), reply.clone()),
            marks: marks::Thread::start(models.clone(), reply.clone()),
            inbox: Mutex::new(Inbox { learner: Learner::new(models, reply.clone()), are_rows_next: false }),
            reply,
        }
    }

    /// Takes a message of the page and returns at once.
    pub fn message(&self, text: &str) {
        let message = match serde_json::from_str::<Value>(text) {
            Ok(message) => message,
            Err(error) => return self.reply.send(failed(None, &Problem::bad(format!("not JSON: {error}")))),
        };
        if let Err(problem) = self.take(&message) {
            self.reply.send(failed(call_of(&message), &problem));
        }
    }

    /// Takes the bytes of an ArrayBuffer: sound, 16-bit samples at 16 kHz, or rows of a photo if the last message said so.
    pub fn sound(&self, bytes: &[u8]) {
        let result = {
            let mut inbox = self.lock();
            if std::mem::take(&mut inbox.are_rows_next) { inbox.learner.rows(bytes) } else { self.speech.sound(bytes) }
        };
        if let Err(problem) = result {
            self.reply.send(failed(None, &problem));
        }
    }

    /// Waits until all speech and harakat are answered; learning is stopped. Without it, dropping the engine ends its
    /// threads too, but they finish on their own time.
    pub fn finish(self) {
        self.speech.finish();
        self.marks.finish();
    }

    fn take(&self, message: &Value) -> Result<(), Problem> {
        match text_of(message, "type")? {
            "abilities" => {
                let abilities = self.lock().learner.files.abilities();
                self.reply.done(call_of(message), abilities);
                Ok(())
            }
            "load" | "unload" | "start" | "pace" | "stop" | "cancel" => self.speech.take(message),
            "load-harakat" | "marks" => self.marks.take(message),
            "rows" => {
                self.lock().are_rows_next = true;
                Ok(())
            }
            "learn" | "page" | "read" | "stop-learning" => self.lock().learner.take(message),
            other => Err(Problem::bad(format!("unknown type {other:?}"))),
        }
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, Inbox> {
        self.inbox.lock().unwrap_or_else(|error| error.into_inner())
    }
}

/// For the test program, whose input is text.
pub fn from_base64(text: &str) -> Option<Vec<u8>> {
    base64::decode(text).ok()
}
