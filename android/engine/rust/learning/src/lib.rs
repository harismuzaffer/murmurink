//! browser/learning for native programs: build.py puts its other files beside this one, with learning.patch.

mod cutting;
mod drawing;
mod font;
mod grid;
mod kernel;
mod learning;
mod letters;
mod network;
mod numbers;
mod page;
mod profile;
mod reader;
mod samples;
mod threads;
mod urdu;
mod vision;

use font::BaseFont;
use learning::Learner;
use letters::Language;
use network::Network;
use page::Intake;
pub use profile::Profile;
use reader::Reader;
pub use threads::{Stopped, with_threads};

/// The code of a problem that the page can explain.
pub type Problem = &'static str;

/// A page photo that arrives in grey rows.
pub struct Photo {
    page: Intake,
    width: usize,
    missing: usize, // rows
}

impl Photo {
    /// Both sides must be at least 1.
    pub fn new(height: usize, width: usize) -> Photo {
        Photo { page: Intake::new(height, width), width, missing: height }
    }

    /// The next rows. False if they are not whole, or more than the photo has.
    pub fn add(&mut self, grey: &[u8]) -> bool {
        let rows = grey.len() / self.width;
        if grey.len() % self.width != 0 || rows > self.missing {
            return false;
        }
        grey.chunks_exact(self.width).for_each(|row| self.page.add(row));
        self.missing -= rows;
        true
    }

    pub fn is_whole(&self) -> bool {
        self.missing == 0
    }
}

/// A network and the letters that it reads, as browser/learning/build.py wrote them.
pub struct ReaderFiles {
    pub language: String, // "ar" or "ur"
    pub weights: Vec<u16>,
    pub letters: String,
}

/// Learns one handwriting. The weights of the readers (up to 41 MB) are lent to it, so that they are in memory only once.
pub struct Learning {
    learner: Learner,
    _weights: Vec<Vec<u16>>, // after `learner`, because fields are dropped in this order
}

impl Learning {
    /// `pages` reads the pages. `writes` is for a hand that shall write another language than theirs. None if the files do
    /// not fit this program, or if the one cannot be learned from the other.
    pub fn new(pages: ReaderFiles, writes: Option<ReaderFiles>, font: &[i16]) -> Option<Learning> {
        let mut kept = Vec::new();
        let mut open = |files: ReaderFiles| {
            // SAFETY: the numbers of a Vec stay where they are when it moves, they never change, and `learner`, their only user,
            // is dropped first and never leaves this struct.
            let lent: &'static [u16] = unsafe { std::slice::from_raw_parts(files.weights.as_ptr(), files.weights.len()) };
            kept.push(files.weights);
            // The learning of English will begin here: `language` tells which kind it is.
            Reader::new(Language::named(&files.language)?, Network::new(lent)?, &files.letters)
        };
        let reader = open(pages)?;
        let writer = match writes { Some(files) => Some(open(files)?), None => None };
        Some(Learning { learner: Learner::new(reader, writer, BaseFont::new(font)?)?, _weights: kept })
    }

    /// Reads a page and takes its letters apart. `text` is what it says, or "". `report` gets the share that is done.
    pub fn read(&mut self, photo: Photo, text: &str, report: &mut dyn FnMut(f64)) -> Result<(), Problem> {
        self.learner.take_apart(photo.page.finished(), text, report)
    }

    /// Makes the hand after the last page. `report` gets the share that is done.
    pub fn finish(&mut self, report: &mut dyn FnMut(f64)) -> Result<Profile, Problem> {
        let mut hand = self.learner.finish(report)?;
        Ok(profile::write(&mut hand, &self.learner.font))
    }
}

/// Runs a network on one line, for the tests: what it makes of a picture that is `height` rows high, of which `writing` columns
/// are not padding. Log-probabilities, one row per step. None if the file is damaged.
pub fn run_network(weights: Vec<u16>, line: Vec<f32>, height: usize, writing: usize) -> Option<Vec<f32>> {
    Some(Network::new(weights.leak())?.scores(line, height, writing))
}
