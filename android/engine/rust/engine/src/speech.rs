//! The recogniser in a thread of its own. The page sends sound at any time; the thread reads all that has come, then answers
//! with what the recogniser said, as web/engine/tinyasr.js gets it from WebAssembly.

use crate::cores;
use crate::log::log;
use crate::files::{DETECTOR, Files, VOICE, damaged, pack_of};
use crate::following::Follower;
use crate::memory;
use crate::messages::{Problem, Reply, call_of, count_of, failed, guarded, text_of, texts_of};
use serde_json::{Value, json};
use std::collections::HashMap;
use std::sync::Arc;
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread::{Builder, JoinHandle};
use std::time::Instant;
use tinyasr::{Event, Models, Options, Pace, SAMPLE_RATE, Session, Word, lid};

const EXPECTED_BONUS: f32 = 1.25; // as in khatt/speech/tinyasr.py; the measurements are in docs/tickets/S3.md
const LANGUAGE: &str = "language";

enum Order {
    Message(Value),
    Sound(Vec<f32>),
}

pub struct Thread {
    orders: Sender<Order>,
    handle: JoinHandle<()>,
}

impl Thread {
    pub fn start(files: Files, reply: Reply) -> Thread {
        let (sender, orders) = channel();
        let work = move || {
            Desk { shelf: Shelf::new(files), reply, recording: None, waiting: Vec::new(), is_stopping: false }.work(orders);
        };
        let handle = Builder::new().name("khatt-speech".into()).spawn(work).expect("a thread");
        Thread { orders: sender, handle }
    }

    /// Waits until everything is answered.
    pub fn finish(self) {
        drop(self.orders);
        let _ = self.handle.join(); // it has reported its own mistakes
    }

    pub fn take(&self, message: &Value) -> Result<(), Problem> {
        self.send(Order::Message(message.clone()))
    }

    /// 16-bit samples, the low byte first.
    pub fn sound(&self, bytes: &[u8]) -> Result<(), Problem> {
        if bytes.len() % 2 != 0 {
            return Err(Problem::bad("half a sample of sound"));
        }
        let samples = bytes.chunks_exact(2).map(|two| i16::from_le_bytes([two[0], two[1]]) as f32 / 32768.0);
        self.send(Order::Sound(samples.collect()))
    }

    fn send(&self, order: Order) -> Result<(), Problem> {
        self.orders.send(order).map_err(|_| Problem::new("speech_failed", "the thread has ended"))
    }
}

/// What lies before the thread.
struct Desk {
    shelf: Shelf,
    reply: Reply,
    recording: Option<Recording>,
    waiting: Vec<f32>, // sound that has not been read yet
    is_stopping: bool,
}

struct Recording {
    number: u64, // every answer names it
    heard: usize, // samples
    source: Source,
}

/// One language, or whichever is spoken.
enum Source {
    One(Reader),
    Any(Box<Follower>),
}

impl Desk {
    fn work(&mut self, orders: Receiver<Order>) {
        // Work begins only after everything that is already here was taken: the recogniser must get waiting sound in one
        // piece, or it falls behind (docs/tickets/B1.md).
        while let Ok(first) = orders.recv() {
            for order in std::iter::once(first).chain(std::iter::from_fn(|| orders.try_recv().ok())) {
                match order {
                    Order::Sound(samples) if self.recording.is_some() => self.waiting.extend(samples),
                    Order::Sound(_) => {} // of a recording that was cancelled
                    Order::Message(message) => self.take(&message),
                }
            }
            if let Err(problem) = guarded(|| self.read()) {
                self.fail(&problem);
            }
        }
    }

    fn take(&mut self, message: &Value) {
        let call = call_of(message);
        match guarded(|| self.obey(message)) {
            Ok(result) if call.is_some() => self.reply.done(call, result),
            Ok(_) => {}
            Err(problem) if call.is_some() => self.reply.send(failed(call, &problem)),
            Err(problem) => {
                let mut answer = failed(None, &problem);
                answer["recording"] = message.get("recording").cloned().unwrap_or(Value::Null);
                self.reply.send(answer);
            }
        }
    }

    fn obey(&mut self, message: &Value) -> Result<Value, Problem> {
        match text_of(message, "type")? {
            "load" => {
                let began = Instant::now();
                self.shelf.pack(text_of(message, LANGUAGE)?)?;
                return Ok(json!({ "ms": milliseconds(began), "memory": memory::used() }));
            }
            "unload" => {
                self.cancel();
                self.shelf.clear();
            }
            "start" => {
                self.cancel();
                let number = count_of(message, "recording")?;
                self.shelf.choose_cores();
                self.recording = Some(Recording { number, heard: 0, source: self.shelf.open(message)? });
            }
            "pace" => {
                let pace = pace_of(message)?;
                match self.recording.as_mut().map(|recording| &mut recording.source) {
                    Some(Source::One(reader)) => reader.session.set_pace(pace),
                    Some(Source::Any(follower)) => follower.set_pace(pace),
                    None => {}
                }
            }
            "stop" => self.is_stopping = self.recording.is_some(),
            _ => self.cancel(),
        }
        Ok(Value::Null)
    }

    fn cancel(&mut self) {
        self.recording = None;
        self.waiting.clear();
        self.is_stopping = false;
    }

    fn fail(&mut self, problem: &Problem) {
        let mut answer = failed(None, problem);
        answer["recording"] = json!(self.recording.as_ref().map(|recording| recording.number));
        self.cancel();
        self.reply.send(answer);
    }

    /// Reads the waiting sound, and ends the recording if the page has said so.
    fn read(&mut self) -> Result<(), Problem> {
        let Some(recording) = &mut self.recording else { return Ok(()) };
        if !self.waiting.is_empty() {
            let sound = std::mem::take(&mut self.waiting);
            let began = Instant::now();
            recording.heard += sound.len();
            let events = recording.source.push(&sound, &mut self.shelf)?;
            self.reply.send(json!({
                "type": "heard", "recording": recording.number, "samples": sound.len(),
                "seconds": recording.heard as f64 / SAMPLE_RATE as f64, "events": events, "hold": recording.source.hold(),
                "readings": recording.source.readings(), "ms": milliseconds(began), "memory": memory::used(),
            }));
        }
        if self.is_stopping {
            let began = Instant::now();
            let events = recording.source.finish(&mut self.shelf)?;
            self.reply.send(json!({
                "type": "finished", "recording": recording.number, "events": events, "ms": milliseconds(began),
            }));
            self.cancel();
        }
        Ok(())
    }
}

impl Source {
    fn push(&mut self, sound: &[f32], shelf: &mut Shelf) -> Result<Vec<Value>, Problem> {
        match self {
            Source::One(reader) => Ok(reader.push(sound)),
            Source::Any(follower) => follower.push(sound, shelf),
        }
    }

    fn finish(&mut self, shelf: &mut Shelf) -> Result<Vec<Value>, Problem> {
        match self {
            Source::One(reader) => Ok(reader.finish()),
            Source::Any(follower) => follower.finish(shelf),
        }
    }

    /// The second after which no word may settle yet.
    fn hold(&self) -> Option<f64> {
        match self {
            Source::One(_) => None,
            Source::Any(follower) => follower.hold(),
        }
    }

    fn readings(&self) -> u32 {
        match self {
            Source::One(reader) => reader.session.readings,
            Source::Any(follower) => follower.readings(),
        }
    }
}

/// The loaded models. A language is loaded when it is first needed, and stays until `unload`.
pub struct Shelf {
    files: Files,
    asked: Option<usize>, // threads, for measurements only
    threads: usize,
    packs: HashMap<String, Arc<Models>>,
    detector: Option<Arc<lid::Model>>,
}

impl Shelf {
    fn new(files: Files) -> Shelf {
        let asked = std::env::var("KHATT_THREADS").ok().and_then(|text| text.parse().ok());
        Shelf { files, asked, threads: asked.unwrap_or(1), packs: HashMap::new(), detector: None }
    }

    /// Before each recording, by the thread that will compute and while no reader uses a model. The models get new helper
    /// threads: those take over the cores of this thread when they start, and never again.
    fn choose_cores(&mut self) {
        self.threads = self.asked.unwrap_or_else(cores::choose);
        for pack in self.packs.values_mut().filter_map(Arc::get_mut) {
            pack.set_threads(self.threads);
        }
        if let Some(detector) = self.detector.as_mut().and_then(Arc::get_mut) {
            detector.set_threads(self.threads);
        }
        log(&format!("recording: {} threads on cores {:?}", self.threads, cores::allowed()));
    }

    fn clear(&mut self) {
        self.packs.clear();
        self.detector = None;
    }

    pub fn pack(&mut self, language: &str) -> Result<Arc<Models>, Problem> {
        if let Some(pack) = self.packs.get(language) {
            return Ok(pack.clone());
        }
        let file = pack_of(language).ok_or_else(|| Problem::bad(format!("unknown language {language:?}")))?;
        let part = self.files.part(file)?;
        let voice = self.files.read(VOICE)?;
        let mut pack = Models::load_part(&part.path, part.start, part.size, &voice).map_err(|reason| damaged(file, reason))?;
        pack.set_threads(self.threads);
        let pack = Arc::new(pack);
        self.packs.insert(language.to_owned(), pack.clone());
        Ok(pack)
    }

    /// The model that finds speech and names its language.
    pub fn detector(&mut self) -> Result<Arc<lid::Model>, Problem> {
        if let Some(detector) = &self.detector {
            return Ok(detector.clone());
        }
        let mut detector = lid::Model::from_bytes(&self.files.read(DETECTOR)?).map_err(|reason| damaged(DETECTOR, reason))?;
        detector.set_vad(&self.files.read(VOICE)?).map_err(|reason| damaged(VOICE, reason))?;
        detector.set_threads(self.threads);
        let detector = Arc::new(detector);
        self.detector = Some(detector.clone());
        Ok(detector)
    }

    /// Begins to read in a language.
    pub fn reader(&mut self, language: &str, manner: &Manner) -> Result<Reader, Problem> {
        let pack = self.pack(language)?;
        // SAFETY: only the lifetime is changed. The Reader keeps the pack alive, and its session is dropped first.
        let lent: &'static Models = unsafe { &*Arc::as_ptr(&pack) };
        // A clock that stands still makes the result independent of the computer's speed; only tests ask for it.
        let clock = manner.is_still.then(|| Box::new(|| 0.0) as Box<dyn Fn() -> f64>);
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

    /// What a start message asks for. With `others`, languages and what is expected in each, it follows the speaker.
    fn open(&mut self, message: &Value) -> Result<Source, Problem> {
        let language = text_of(message, LANGUAGE)?;
        let mut manner = Manner {
            expected: HashMap::from([(language.to_owned(), texts_of(message, "expected")?)]),
            pace: message.get("pace").map(|_| pace_of(message)).transpose()?,
            is_still: message.get("still").and_then(Value::as_bool).unwrap_or(false),
        };
        let none = serde_json::Map::new();
        let others = message.get("others").map_or(Some(&none), Value::as_object);
        let others = others.ok_or_else(|| Problem::bad("\"others\" must be an object"))?;
        for (other, _) in others.iter().filter(|(other, _)| *other != language) {
            pack_of(other).ok_or_else(|| Problem::bad(format!("unknown language {other:?}")))?;
            manner.expected.insert(other.clone(), texts_of(&message["others"], other)?);
        }
        if manner.expected.len() == 1 {
            return Ok(Source::One(self.reader(language, &manner)?));
        }
        Ok(Source::Any(Box::new(Follower::new(language, manner, self)?)))
    }
}

/// How a recording is read, in whichever language.
pub struct Manner {
    /// By language: phrases that are likely to be said.
    pub expected: HashMap<String, Vec<String>>,
    pub pace: Option<Pace>,
    pub is_still: bool,
}

/// Reads sound in one language.
pub struct Reader {
    pub session: Session<'static>,
    _pack: Arc<Models>, // after the session, which uses it: fields are dropped in this order
}

impl Reader {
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
fn pace_of(message: &Value) -> Result<Pace, Problem> {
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

fn milliseconds(began: Instant) -> f64 {
    began.elapsed().as_secs_f64() * 1000.0
}
