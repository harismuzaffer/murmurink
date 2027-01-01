//! Learns an English handwriting: murmurink/handwriting/english/ once more, one file here for each there. The cleaning of the page,
//! the network and the joining of samples are those of the other languages.
//!
//! A Latin word seen in a mirror runs from right to left, like an Arabic one. So samples are kept mirrored, and the code that
//! joins, spaces and varies Arabic letters is used for them as it is.

mod cutting;
mod drawing;
mod learning;
mod pages;
mod profile;
mod samples;
mod words;

use crate::font::BaseFont;
use crate::grid::Grid;
use crate::learning::Problem;
use crate::profile::Profile;
use crate::reader::Reader;
use learning::{Measured, measure};
use pages::read_written_page;
use words::WordList;

/// Learns from one page after the other.
pub struct Learner {
    reader: Reader,
    words: WordList,
    font: BaseFont,
    pages: Vec<Measured>,
}

impl Learner {
    pub fn new(reader: Reader, font: BaseFont) -> Learner {
        Learner { words: WordList::unpack(&reader.word_list), reader, font, pages: Vec::new() }
    }

    /// Read one page and cut its words into letters. A page with an empty text is read by the reader itself; only words that it
    /// is sure of are used then. `progress` gets the share of this page that is done.
    pub fn take_apart(&mut self, grey: Grid<u8>, text: &str, progress: &mut dyn FnMut(f64)) -> Result<(), Problem> {
        let page = read_written_page(grey, text, &self.reader, &self.words, progress)?;
        self.pages.push(measure(page));
        Ok(())
    }

    /// Make a hand of all pages, and check it with the reader.
    pub fn finish(&mut self, progress: &mut dyn FnMut(f64)) -> Result<Profile, Problem> {
        let mut hand = learning::make_hand(std::mem::take(&mut self.pages));
        learning::read_alone(&mut hand, &self.reader, &mut |done| progress(0.05 + 0.2 * done));
        learning::practise(&mut hand, &self.reader, &self.font, &mut |done| progress(0.25 + 0.25 * done));
        learning::repair_words(&mut hand, &self.reader, &self.font, &mut |done| progress(0.5 + 0.5 * done));
        Ok(profile::write(&hand))
    }
}
