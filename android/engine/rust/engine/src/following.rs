//! Notices that the speaker has gone over to another language, and follows. A port of murmurink/speech/noticing.py, where the
//! reasons for the rules and their numbers are; tests/android/engine/ and tests/engine/ compare them: change them together.
//! browser/build.py builds this file into the program for the browser too.
//!
//! This is the part that listens. Which words are shown and settled is web/engine/following.js, which gets two
//! things more than usual: an event `turn` where the phrase that began at `start` is read again in another language,
//! and the second after which no word may settle yet.

use crate::messages::Problem;
use crate::speech::{Manner, Reader, Shelf};
use serde_json::{Value, json};
use std::collections::HashMap;
use tinyasr::lid::Mode;
use tinyasr::{Pace, SAMPLE_RATE};

const LOOK_EVERY: f64 = 0.1; // seconds between two looks for the start or end of a phrase
const PAUSE: f64 = 0.5; // seconds of silence that end a phrase
const ONSET: f64 = 0.4; // seconds in which speech must have begun
const LEAD: f64 = 0.1; // and this much before them belongs to the phrase too
const CHECKS: [f64; 4] = [1.0, 1.4, 2.2, 3.2]; // seconds of speech after which the language is checked
const SHORTEST: f64 = 0.7; // seconds of speech that are enough for a check when the phrase is over
const LEAVE_AFTER: f64 = 1.4; // and to go anywhere but back to the chosen language

const SURE: f64 = 0.9; // the present language is this likely: no more checks in this phrase
const DOUBT: f64 = 0.5; // it is less likely than this: the recognisers are asked too
const POSSIBLE: f64 = 0.01; // languages less likely than this are not tried
const LEAVE: f64 = 3.0; // by how much another language must be better,
const COME_BACK: f64 = 2.0; // and by how much if it is the one that the user has chosen
const READS_WELL: f64 = 1.0; // what it must reach in any case
const EACH_WELL: f64 = 0.6; // so sure must its recogniser be of the average piece of a word,
const SHORT: f64 = 2.2; // and in less speech than this many seconds
const AHEAD: f64 = 1.0; // it must also read this much better than the recogniser of the present language
const READING_WEIGHT: f64 = 0.3; // of what the recognisers say, against the small model
const ALMOST_NONE: f64 = 0.001; // keeps the logarithm finite

/// One recording that follows the speaker into another language.
pub struct Follower {
    manner: Manner,
    languages: Vec<String>, // in a fixed order
    chosen: String,
    language: String, // the one in use
    reader: Reader,
    earlier_readings: u32, // of the readers before this one
    // All places in the recording are counted in samples.
    sound: Vec<f32>, // the end of the recording, as far as it may be needed again
    heard: usize, // the length of the recording
    looked: usize, // up to where phrases have been looked for
    phrase: Option<usize>, // where the present phrase starts; None in a pause
    checks: Vec<f64>, // still to be made in this phrase
    hold: Option<usize>,
}

impl Follower {
    pub fn new(language: &str, manner: Manner, shelf: &mut Shelf) -> Result<Follower, Problem> {
        shelf.detector()?; // a damaged file must show now, not in the middle of a sentence
        let reader = shelf.reader(language, &manner)?;
        let mut languages: Vec<String> = manner.expected.keys().cloned().collect();
        languages.sort(); // ar, en, ur, as in Python
        Ok(Follower {
            manner, languages, chosen: language.into(), language: language.into(), reader, earlier_readings: 0,
            sound: Vec::new(), heard: 0, looked: 0, phrase: None, checks: Vec::new(), hold: None,
        })
    }

    pub fn set_pace(&mut self, pace: Pace) {
        self.manner.pace = Some(pace);
        self.reader.session.set_pace(pace);
    }

    pub fn readings(&self) -> u32 {
        self.earlier_readings + self.reader.session.readings
    }

    pub fn hold(&self) -> Option<f64> {
        self.hold.map(|place| place as f64 / SAMPLE_RATE as f64)
    }

    pub fn push(&mut self, sound: &[f32], shelf: &mut Shelf) -> Result<Vec<Value>, Problem> {
        self.sound.extend_from_slice(sound);
        self.heard += sound.len();
        let mut events = self.reader.push(sound);
        // Step by step, also when much sound comes at once, so that no pause in it is missed.
        while self.looked + samples(LOOK_EVERY) <= self.heard {
            self.looked += samples(LOOK_EVERY);
            self.look(shelf, &mut events)?;
        }
        self.forget_sound();
        Ok(events)
    }

    pub fn finish(&mut self, shelf: &mut Shelf) -> Result<Vec<Value>, Problem> {
        let mut events = Vec::new();
        self.end_phrase(self.heard, shelf, &mut events)?;
        events.extend(self.reader.finish());
        Ok(events)
    }

    // --- Phrases

    /// Look at the sound up to `looked`: has a phrase begun or ended, and is a check due?
    fn look(&mut self, shelf: &mut Shelf, events: &mut Vec<Value>) -> Result<(), Problem> {
        let Some(phrase) = self.phrase else {
            if self.has_speech(ONSET, shelf)? {
                let start = self.looked.saturating_sub(samples(ONSET + LEAD));
                (self.phrase, self.hold) = (Some(start), Some(start));
                self.checks = CHECKS.to_vec();
            }
            return Ok(());
        };
        if !self.has_speech(PAUSE, shelf)? {
            return self.end_phrase(self.looked, shelf, events);
        }
        if self.checks.first().is_some_and(|&check| self.looked - phrase >= samples(check)) {
            let speech = only_speech(self.cut(phrase, self.looked), shelf)?;
            if speech.len() >= samples(self.checks[0]) {
                self.checks.retain(|&check| speech.len() < samples(check));
                self.check(phrase, &speech, shelf, events)?;
            }
        }
        Ok(())
    }

    /// A last check with all of the phrase, unless its language is clear.
    fn end_phrase(&mut self, end: usize, shelf: &mut Shelf, events: &mut Vec<Value>) -> Result<(), Problem> {
        if let Some(phrase) = self.phrase.filter(|_| !self.checks.is_empty()) {
            let speech = only_speech(self.cut(phrase, end), shelf)?;
            if speech.len() >= samples(SHORTEST) {
                self.check(phrase, &speech, shelf, events)?;
            }
        }
        (self.phrase, self.hold) = (None, None);
        self.checks.clear();
        Ok(())
    }

    fn check(&mut self, phrase: usize, speech: &[f32], shelf: &mut Shelf, events: &mut Vec<Value>) -> Result<(), Problem> {
        let (language, is_clear) = self.judge(speech, shelf)?;
        if language != self.language {
            self.go_over(phrase, language, shelf, events)?;
        }
        if is_clear {
            self.checks.clear();
        }
        if self.checks.is_empty() {
            self.hold = None;
        }
        Ok(())
    }

    /// Read the present phrase again, in this language.
    fn go_over(&mut self, phrase: usize, language: String, shelf: &mut Shelf, events: &mut Vec<Value>) -> Result<(), Problem> {
        self.earlier_readings += self.reader.session.readings;
        self.reader = shelf.reader(&language, &self.manner)?;
        self.language = language;
        events.push(json!({ "type": "turn", "language": self.language, "start": phrase as f64 / SAMPLE_RATE as f64 }));
        let again = self.cut(phrase, self.heard).to_vec();
        events.extend(self.reader.push(&again));
        Ok(())
    }

    // --- Languages

    /// The language to go on in, and whether that is so clear that no further check is needed.
    fn judge(&self, speech: &[f32], shelf: &mut Shelf) -> Result<(String, bool), Problem> {
        let present = self.language.as_str();
        let chances = self.chances(speech, shelf)?;
        if chances[present] > DOUBT {
            return Ok((present.into(), chances[present] > SURE));
        }
        let is_long = speech.len() >= samples(LEAVE_AFTER);
        let is_allowed = |one: &str| is_long || one == present || one == self.chosen;
        let allowed: Vec<&str> = self.languages.iter().map(String::as_str).filter(|one| is_allowed(one)).collect();
        if allowed.len() == 1 {
            return Ok((present.into(), false));
        }
        let tried: Vec<&str> = allowed.into_iter().filter(|one| *one == present || chances[*one] > POSSIBLE).collect();
        // How well each recogniser reads the speech: in all, and per piece.
        let mut fits: HashMap<&str, (f64, f64)> = tried.iter().map(|one| (*one, (0.0, 0.0))).collect();
        for &one in &tried {
            let pieces = shelf.pack(one)?.try_on(speech, one).map_err(|reason| Problem::new("speech_failed", reason))?;
            let fit: f64 = pieces.iter().map(|(_, likely)| *likely as f64 + 1.0).sum(); // many pieces that are likely
            let each = fit / pieces.len().max(1) as f64;
            // The Urdu recogniser can write English too. Then it speaks for English, a little less than that one itself.
            let (whom, fit) = if one == "ur" && fits.contains_key("en") && is_mostly_latin(&pieces) { ("en", 0.9 * fit) } else { (one, fit) };
            if fit > fits[whom].0 {
                fits.insert(whom, (fit, each));
            }
        }
        let score = |one: &str| (chances[one] + ALMOST_NONE).ln() + READING_WEIGHT * fits[one].0;
        let best = tried.iter().copied().reduce(|best, one| if score(one) > score(best) { one } else { best }).unwrap_or(present);
        let needed = score(present) + if best == self.chosen { COME_BACK } else { LEAVE };
        let is_better = score(best) > needed.max(READS_WELL);
        let is_ahead = speech.len() >= samples(SHORT) || fits[best].0 > fits[present].0 + AHEAD;
        let is_clear = best == self.chosen || (fits[best].1 > EACH_WELL && is_ahead);
        Ok((if is_better && is_clear { best } else { present }.into(), false))
    }

    /// How likely each language is for this speech. Together they are 1, or 0 if none of them fits.
    fn chances(&self, speech: &[f32], shelf: &mut Shelf) -> Result<HashMap<&str, f64>, Problem> {
        let detector = shelf.detector()?;
        let allowed: Vec<&str> = self.languages.iter().map(String::as_str).collect();
        let found = detector.restrict(&detector.predict_parallel(speech, Mode::Fast), &allowed);
        let place = |one: &str| detector.languages().iter().position(|known| known == one);
        let chances = allowed.iter().map(|one| (*one, place(one).map_or(0.0, |place| found[place] as f64)));
        let mut chances: HashMap<&str, f64> = chances.collect();
        let total: f64 = chances.values().sum();
        if total > 0.0 {
            chances.values_mut().for_each(|chance| *chance /= total);
        }
        Ok(chances)
    }

    // --- Sound

    fn has_speech(&self, seconds: f64, shelf: &mut Shelf) -> Result<bool, Problem> {
        Ok(!only_speech(self.cut(self.looked.saturating_sub(samples(seconds)), self.looked), shelf)?.is_empty())
    }

    /// The sound between two places of the recording.
    fn cut(&self, start: usize, end: usize) -> &[f32] {
        let first = self.heard - self.sound.len();
        &self.sound[start.saturating_sub(first)..end.saturating_sub(first)]
    }

    /// Keep the phrase while its language is not clear, and always enough for the next look.
    fn forget_sound(&mut self) {
        let mut needed = self.looked.saturating_sub(samples(PAUSE + ONSET));
        if let Some(phrase) = self.phrase.filter(|_| !self.checks.is_empty()) {
            needed = needed.min(phrase);
        }
        let first = self.heard - self.sound.len();
        self.sound.drain(..needed.saturating_sub(first));
    }
}

/// Only the parts of a sound in which somebody speaks.
fn only_speech(sound: &[f32], shelf: &mut Shelf) -> Result<Vec<f32>, Problem> {
    Ok(shelf.detector()?.speech(sound).unwrap_or_default())
}

/// Whether more pieces have Latin letters than Arabic ones.
fn is_mostly_latin(pieces: &[(String, f32)]) -> bool {
    let latin = |piece: &str| piece.contains(|c: char| c.is_ascii_alphabetic()) as i32;
    let arabic = |piece: &str| piece.contains(|c: char| ('\u{600}'..='\u{6ff}').contains(&c)) as i32;
    pieces.iter().map(|(piece, _)| latin(piece) - arabic(piece)).sum::<i32>() > 0
}

/// How many samples these seconds are.
fn samples(seconds: f64) -> usize {
    (seconds * SAMPLE_RATE as f64).round() as usize
}
