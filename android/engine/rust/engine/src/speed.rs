//! Times the recogniser on a phone, as a normal program: android/engine/phone-speed.sh runs it.
//!
//! khatt-speed read PACK VOICE clip.wav THREADS SECONDS         one reading after the other: how fast is one?
//! khatt-speed live PACK VOICE clip.wav THREADS SECONDS PACING  as in dictation, in real time: does the phone keep up, and cool?
//! THREADS is a number, or "auto" for the engine's own choice of threads and cores. PACING is a file that
//! android/engine/pacing.mjs writes. TINYASR_KERNEL=neon|dot|i8mm chooses the kind of multiplication.

use khatt_engine::cores;
use serde_json::Value;
use std::time::{Duration, Instant};
use tinyasr::{Event, Models, Options, Pace, SAMPLE_RATE, Session};

const WINDOW: usize = 6 * SAMPLE_RATE as usize; // with the 0.8 s of silence after it 6.8 s, the longest live reading
const PIECE: usize = SAMPLE_RATE as usize / 50; // 20 ms, as the microphone sends it
const PART: f64 = 30.0; // seconds that are put together in one line of the results

fn main() {
    let given: Vec<String> = std::env::args().skip(1).collect();
    let [kind, pack, voice, clip, threads, seconds, rest @ ..] = given.as_slice() else {
        eprintln!("khatt-speed read|live PACK VOICE clip.wav THREADS|auto SECONDS [PACING]");
        std::process::exit(2);
    };
    let mut models = Models::load_file(pack, voice).expect("the models");
    let threads = if threads == "auto" { cores::choose() } else { threads.parse().expect("the number of threads") };
    models.set_threads(threads);
    let wav = std::fs::read(clip).expect("the recording");
    let sound: Vec<f32> = wav[44..].chunks_exact(2).map(|two| i16::from_le_bytes([two[0], two[1]]) as f32 / 32768.0).collect();
    let seconds = seconds.parse().expect("the seconds");
    println!("{kind}, {threads} threads {}", rest.join(" "));
    match rest {
        [pacing] => live(&models, &sound, seconds, Pacer::load(pacing)),
        _ => read(&models, &sound, seconds),
    }
}

fn read(models: &Models, sound: &[f32], seconds: f64) {
    let language = models.langs()[0].to_owned();
    let one = || {
        let began = Instant::now();
        std::hint::black_box(models.try_on(&sound[..WINDOW.min(sound.len())], &language).expect("a reading"));
        began.elapsed().as_secs_f64()
    };
    one(); // the first one still fetches memory
    let start = Instant::now();
    let mut times = Vec::new();
    while start.elapsed().as_secs_f64() < seconds {
        times.push(one());
    }
    println!("  {:4} readings: {}", times.len(), spread(&mut times));
}

fn live(models: &Models, sound: &[f32], seconds: f64, mut pacer: Pacer) {
    let mut session = Session::new(models, models.langs()[0], Options::default()).expect("a recording");
    session.set_pace(pacer.pace());
    let start = Instant::now();
    let (mut done, mut busy, mut late, mut part) = (0, 0.0, 0f64, 1.0);
    let mut steps = Vec::new(); // times of steps that also read again
    let (mut newest, mut news_at) = (String::new(), f64::NEG_INFINITY);
    let mut now = 0.0;
    while now < seconds {
        let ready = (start.elapsed().as_secs_f64() * SAMPLE_RATE as f64) as usize / PIECE * PIECE;
        if ready == done {
            std::thread::sleep(Duration::from_millis(2));
        } else {
            let piece: Vec<f32> = (done..ready).map(|i| sound[i % sound.len()]).collect(); // the clip again and again
            let (began, readings) = (Instant::now(), session.readings);
            let events = session.push(&piece);
            let spent = began.elapsed().as_secs_f64();
            if session.readings > readings {
                steps.push(spent);
            }
            busy += spent;
            done = ready;
            let heard = done as f64 / SAMPLE_RATE as f64;
            late = late.max(start.elapsed().as_secs_f64() - heard);
            if let Some(words) = events.iter().rev().find_map(words_of).filter(|words| *words != newest) {
                (newest, news_at) = (words, heard);
            }
            if pacer.note(piece.len() as f64 / SAMPLE_RATE as f64, spent, heard - news_at) {
                session.set_pace(pacer.pace());
            }
        }
        now = start.elapsed().as_secs_f64();
        if now >= (part * PART).min(seconds) {
            let length = now - (part - 1.0) * PART;
            println!("  {now:4.0} s: busy {:3.0}%, at most {:4.0} ms behind, level {}, readings {}",
                     100.0 * busy / length, 1000.0 * late, pacer.level, spread(&mut steps));
            (busy, late, part) = (0.0, 0.0, part + 1.0);
        }
    }
}

fn words_of(event: &Event) -> Option<String> {
    match event {
        Event::Partial { open, tail } => Some(open.iter().chain(tail).map(|word| word.text.as_str()).collect::<Vec<_>>().join(" ")),
        _ => None,
    }
}

/// The rule of `Pacer` in web/engine/pace.js, for measuring without the page. Its numbers come from there.
struct Pacer {
    given: Value,
    level: usize,
    heard: f64,
    worked: f64,
    fits: f64, // windows in a row in which the next level would have fitted
}

impl Pacer {
    fn load(path: &str) -> Pacer {
        let given: Value = serde_json::from_slice(&std::fs::read(path).expect("the pacing")).expect("the pacing in JSON");
        let level = given["levels"].as_array().expect("levels").len() - 1;
        Pacer { given, level, heard: 0.0, worked: 0.0, fits: 0.0 }
    }

    fn number(&self, name: &str) -> f64 {
        self.given[name].as_f64().expect("a number")
    }

    fn pace(&self) -> Pace {
        let level = &self.given["levels"][self.level];
        let number = |name: &str| level[name].as_f64().expect("a number");
        let samples = |name: &str| (number(name) * 25.0).round() as i64 * (SAMPLE_RATE as i64 / 25);
        Pace {
            context: samples("context"), cap: samples("cap"), refresh: samples("refresh"), rest: number("rest"), short: samples("short"),
            whole: samples("whole"), turn: samples("turn"), chunk: samples("chunk"), peek: samples("peek"), peek_step: samples("peekStep"),
            may_skip_stream: false,
        }
    }

    fn note(&mut self, heard: f64, worked: f64, since_news: f64) -> bool {
        if since_news > self.number("afterNews") {
            return false;
        }
        self.heard += heard;
        self.worked += worked;
        if self.heard < self.number("window") {
            return false;
        }
        let (busy, before) = (self.worked / self.heard, self.level);
        (self.heard, self.worked) = (0.0, 0.0);
        let work = |level: usize| self.given["levels"][level]["work"].as_f64(); // none above the highest level
        let has_room = work(before + 1).is_some_and(|next| busy * next / work(before).expect("the work") < self.number("mostBusy"));
        self.fits = if has_room { self.fits + 1.0 } else { 0.0 };
        if busy > self.number("mostBusy") {
            self.level = before.saturating_sub(1);
        } else if has_room && self.fits >= self.number("calm") {
            self.level = before + 1;
        }
        if self.level != before {
            self.fits = 0.0;
        }
        self.level != before
    }
}

/// Half and 95% of the times, in milliseconds.
fn spread(times: &mut Vec<f64>) -> String {
    times.sort_by(f64::total_cmp);
    let Some(last) = times.len().checked_sub(1) else { return "none".into() };
    let at = |share: f64| 1000.0 * times[(last as f64 * share) as usize];
    let text = format!("half within {:.0} ms, 95% within {:.0} ms", at(0.5), at(0.95));
    times.clear();
    text
}
