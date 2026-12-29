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
mod vision;

use font::BaseFont;
use learning::Learner;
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

/// Learns one handwriting. The weights of the reader (41 MB) are lent to it, so that they are in memory only once.
pub struct Learning {
    learner: Learner,
    _weights: Vec<u16>, // after `learner`, because fields are dropped in this order
}

impl Learning {
    /// Takes the files that browser/learning/build.py describes. None if they do not fit this program.
    pub fn new(weights: Vec<u16>, letters: &str, font: &[i16]) -> Option<Learning> {
        // SAFETY: the numbers of a Vec stay where they are when it moves, they never change, and `learner`, their only user,
        // is dropped first and never leaves this struct.
        let lent: &'static [u16] = unsafe { std::slice::from_raw_parts(weights.as_ptr(), weights.len()) };
        let network = Network::new(lent, letters.chars().count() + 1)?; // number 0 means "no letter"
        let learner = Learner::new(Reader::new(network, letters), BaseFont::new(font)?);
        Some(Learning { learner, _weights: weights })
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
