//! Learns a handwriting in a thread that lives only as long as it takes, because it needs about 200 MB.
//!
//! The page sends `learn`, then for each photo `page` and its rows (`rows`, each followed by an ArrayBuffer), then `read`.

use crate::base64;
use crate::files::{FONT, Files, damaged, reader_of};
use crate::log::log;
use crate::messages::{Problem, Reply, call_of, count_of, failed, guarded, text_of, texts_of};
use khatt_learning::{Learning, Photo, ReaderFiles, Stopped, with_threads};
use serde_json::{Value, json};
use std::panic::{AssertUnwindSafe, catch_unwind, resume_unwind};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Instant;

const MOST_PAGES: usize = 5;
const MOST_PIXELS: u64 = 60_000_000; // as web/engine/learning/picture.js
const THREADS: usize = 4;
// Shares of the progress, as in web/engine/learning/worker.js
const READY: f64 = 0.02;
const READ: f64 = 0.3;
const PRACTISED: f64 = 0.4; // of the rest, as in browser/learning/src/learning.rs

/// Takes the photos, and starts the thread when they are there.
pub struct Learner {
    pub files: Files,
    reply: Reply,
    job: Option<Job>, // whose photos are arriving
    stop: Arc<AtomicBool>, // of the last thread
}

struct Job {
    call: Option<u64>,
    language: String, // of the pages
    writes: String, // what the hand will write
    texts: Vec<String>, // what each page says, or ""
    photos: Vec<Photo>,
}

impl Learner {
    pub fn new(files: Files, reply: Reply) -> Learner {
        Learner { files, reply, job: None, stop: Arc::default() }
    }

    pub fn take(&mut self, message: &Value) -> Result<(), Problem> {
        match message["type"].as_str() {
            Some("learn") => {
                self.stop(); // only one at a time: two would take twice the memory
                let texts = texts_of(message, "texts")?;
                if texts.is_empty() || texts.len() > MOST_PAGES {
                    return Err(Problem::bad("one to five pages can be learned"));
                }
                // Without a language it is Arabic, as in the pages from before there were others.
                let language = message.get("language").map_or(Ok("ar"), |_| text_of(message, "language"))?.to_owned();
                let writes = message.get("writes").map_or(Ok(&*language), |_| text_of(message, "writes"))?.to_owned();
                if reader_of(&language).is_none() || reader_of(&writes).is_none() {
                    return Err(Problem::bad("no handwriting can be learned in this language"));
                }
                self.job = Some(Job { call: call_of(message), language, writes, texts, photos: Vec::new() });
            }
            Some("page") => {
                let (height, width) = (count_of(message, "height")?, count_of(message, "width")?);
                let job = self.job.as_mut().ok_or_else(nothing)?;
                let fits = height > 0 && width > 0 && height.checked_mul(width).is_some_and(|pixels| pixels <= MOST_PIXELS);
                if !fits || job.photos.len() == job.texts.len() || job.photos.last().is_some_and(|photo| !photo.is_whole()) {
                    return Err(Problem::bad("this page does not fit here"));
                }
                job.photos.push(guarded(|| Ok(Photo::new(height as usize, width as usize)))?);
            }
            Some("read") => {
                let job = self.job.take().ok_or_else(nothing)?;
                if job.photos.len() != job.texts.len() || !job.photos.iter().all(Photo::is_whole) {
                    return Err(Problem::bad("a photo is not complete"));
                }
                self.start(job);
            }
            _ => self.stop(),
        }
        Ok(())
    }

    pub fn rows(&mut self, grey: &[u8]) -> Result<(), Problem> {
        let photo = self.job.as_mut().and_then(|job| job.photos.last_mut()).ok_or_else(nothing)?;
        if guarded(|| Ok(photo.add(grey)))? { Ok(()) } else { Err(Problem::bad("these rows do not fit the photo")) }
    }

    fn stop(&mut self) {
        self.job = None;
        self.stop.store(true, Ordering::Relaxed);
    }

    fn start(&mut self, job: Job) {
        let (files, reply, call) = (self.files.clone(), self.reply.clone(), job.call);
        let stop = Arc::<AtomicBool>::default();
        self.stop = stop.clone();
        log(&format!("learning: started, {} for {}, {} pages, {} with a text", job.language, job.writes, job.texts.len(), job.texts.iter().filter(|text| !text.is_empty()).count()));
        let work = move || {
            let began = Instant::now();
            let report = |share: f64| reply.send(json!({ "type": "progress", "call": call, "share": share }));
            // `guarded` would take the silent end of a stopped learning for a mistake, so that is caught inside it.
            let result = guarded(|| match catch_unwind(AssertUnwindSafe(|| with_threads(THREADS, stop, || learn(&files, job, &report)))) {
                Ok(result) => result,
                Err(reason) if reason.is::<Stopped>() => Err(Problem::new("stopped", "the page has stopped it")),
                Err(reason) => resume_unwind(reason),
            });
            let end = result.as_ref().err().map_or("done", |problem| problem.code);
            log(&format!("learning: {end} after {:.1} s", began.elapsed().as_secs_f64()));
            match result {
                Ok(learned) => reply.done(call, learned),
                Err(problem) => reply.send(failed(call, &problem)),
            }
        };
        let thread = std::thread::Builder::new().name("khatt-learning".into()).stack_size(8 << 20).spawn(work);
        if let Err(error) = thread {
            self.reply.send(failed(call, &Problem::new("learning_failed", error.to_string())));
        }
    }
}

impl Drop for Learner {
    fn drop(&mut self) {
        self.stop();
    }
}

fn nothing() -> Problem {
    Problem::bad("nothing is being learned")
}

fn reader_files(files: &Files, language: &str) -> Result<ReaderFiles, Problem> {
    let (reader, letters) = reader_of(language).ok_or_else(|| Problem::bad("this language has no reader"))?;
    Ok(ReaderFiles { language: language.to_owned(), weights: files.read_numbers(reader)?, letters: files.read_text(letters)? })
}

fn learn(files: &Files, job: Job, report: &dyn Fn(f64)) -> Result<Value, Problem> {
    let mut phase = Phase(Instant::now());
    let font: Vec<i16> = files.read_numbers(FONT)?.into_iter().map(|number| number as i16).collect();
    let pages = reader_files(files, &job.language)?;
    let writes = if job.writes == job.language { None } else { Some(reader_files(files, &job.writes)?) };
    let mut learning = Learning::new(pages, writes, &font).ok_or_else(|| damaged("the reader", "does not fit this program"))?;
    report(READY);
    phase.ends("files read");
    let share_of_a_page = (READ - READY) / job.photos.len() as f64;
    for (i, (photo, text)) in job.photos.into_iter().zip(&job.texts).enumerate() {
        let before = READY + share_of_a_page * i as f64;
        let mut is_clean = false;
        let mut tell = |share: f64| {
            if !std::mem::replace(&mut is_clean, true) {
                phase.ends(&format!("page {} cleaned", i + 1)); // the first news of a page
            }
            report(before + share_of_a_page * share);
        };
        let result = learning.read(photo, text, &mut tell);
        phase.ends(&format!("page {} read", i + 1));
        result.map_err(|code| Problem { page: Some(i + 1), ..Problem::new(code, code) })?;
        report(before + share_of_a_page);
    }
    let mut is_practised = false;
    let mut tell = |share: f64| {
        if share >= PRACTISED && !std::mem::replace(&mut is_practised, true) {
            phase.ends("letters collected and practised");
        }
        report(READ + (1.0 - READ) * share);
    };
    let learned = learning.finish(&mut tell).map_err(|code| Problem::new(code, code))?;
    phase.ends("common words tried");
    report(1.0);
    Ok(json!({ "profile": learned.text, "places": learned.places, "ink": base64::encode(&learned.ink) }))
}

/// When the present phase began.
struct Phase(Instant);

impl Phase {
    fn ends(&mut self, name: &str) {
        log(&format!("learning: {name}, {:.1} s", self.0.elapsed().as_secs_f64()));
        self.0 = Instant::now();
    }
}
