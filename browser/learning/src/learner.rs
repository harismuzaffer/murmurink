//! Learns a handwriting in the way that its language needs. lib.rs of the browser and of the native engine both use this.
use crate::font::BaseFont;
use crate::grid::Grid;
use crate::learning::{self, Problem};
use crate::letters::Language;
use crate::profile::{self, Profile};
use crate::reader::Reader;
use crate::english;

pub enum Learner {
    Joining(Box<learning::Learner>), // Arabic and Urdu
    English(Box<english::Learner>),
}

impl Learner {
    /// `writer` is the reader of the language that the hand will write, if that is not the language of the pages. None if one
    /// cannot be learned from the other.
    pub fn new(reader: Reader, writer: Option<Reader>, font: BaseFont) -> Option<Learner> {
        match (reader.language, &writer) {
            (Language::English, None) => Some(Learner::English(Box::new(english::Learner::new(reader, font)))),
            (Language::English, Some(_)) => None,
            _ => learning::Learner::new(reader, writer, font).map(|learner| Learner::Joining(Box::new(learner))),
        }
    }

    /// Read one page and take its letters apart. With an empty text, the reader itself reads the page. `progress` gets the share of
    /// this page that is done.
    pub fn take_apart(&mut self, grey: Grid<u8>, text: &str, progress: &mut dyn FnMut(f64)) -> Result<(), Problem> {
        match self {
            Learner::Joining(learner) => learner.take_apart(grey, text, progress),
            Learner::English(learner) => learner.take_apart(grey, text, progress),
        }
    }

    /// Make a hand of all pages, as it is saved.
    pub fn finish(&mut self, progress: &mut dyn FnMut(f64)) -> Result<Profile, Problem> {
        match self {
            Learner::Joining(learner) => {
                let mut hand = learner.finish(progress)?;
                Ok(profile::write(&mut hand, &learner.font))
            }
            Learner::English(learner) => learner.finish(progress),
        }
    }
}
