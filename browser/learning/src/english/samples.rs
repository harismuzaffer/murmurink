//! Samples of an English hand: murmurink/handwriting/english/samples.py once more. They are kept mirrored.
use super::cutting::CutWord;
use crate::font::BaseFont;
use crate::grid::Grid;
use crate::letters::Letter;
use crate::samples::{Gaps, Repair, Sample};
use crate::vision::{dilate, to_byte};
use std::collections::{HashMap, HashSet};

const FONT_COST: f64 = 3.0; // how much readability the writer's own ink may lose before the base font steps in
pub const LONGEST: usize = 12; // letters kept together

/// Everything needed to write English like one person. Sizes are in pixels.
pub struct Hand {
    pub stroke: f64, // pen width
    pub line_height: f64,
    pub darkness: f64, // grey level of the ink
    pub slant: f64, // columns to the right for each row upwards; samples are kept without it
    pub x_height: f64,
    pub letter_gaps: Gaps, // sideways room between letters that are not joined
    pub word_gaps: Vec<f64>, // and between words
    pub joined: f64, // share of neighbouring letters that are connected
    pub sway: f64, // how far words stray from a straight line
    pub samples: Vec<Sample>, // all of them; elsewhere they are known by their place here
    pub options: Vec<(Vec<char>, Vec<usize>)>, // the samples of the same letters, in the order in which they came
    pub places: HashMap<Vec<char>, usize>, // of the letters in `options`
    pub from_font: HashMap<char, usize>,
    pub repairs: Vec<(String, Repair)>,
}

impl Hand {
    /// Takes out some samples, and letters that have no other.
    pub fn leave_out(&mut self, unwanted: &HashSet<usize>) {
        self.options.iter_mut().for_each(|(_, some)| some.retain(|sample| !unwanted.contains(sample)));
        self.options.retain(|(_, some)| !some.is_empty());
        self.number();
    }

    /// To be called whenever `options` has changed.
    pub fn number(&mut self) {
        self.places = self.options.iter().enumerate().map(|(place, (letters, _))| (letters.clone(), place)).collect();
    }

    /// Samples of exactly these letters. A single letter always has the base font's as well, which costs much.
    pub fn options(&mut self, letters: &[char], font: &BaseFont) -> Vec<usize> {
        let mut some = self.places.get(letters).map_or(Vec::new(), |&place| self.options[place].1.clone());
        if let [letter] = *letters {
            some.push(self.font_sample(letter, font));
        }
        some
    }

    /// The base font's letter in the writer's size and pen width.
    fn font_sample(&mut self, letter: char, font: &BaseFont) -> usize {
        if let Some(&known) = self.from_font.get(&letter) {
            return known;
        }
        let height = font.shape(&alone('x')).body.map_or(1.0, |[_, height, _]| height);
        let scale = self.x_height / height;
        let (ink, base) = font.draw(&alone(letter), (scale, scale), self.stroke);
        self.samples.push(Sample {
            letters: vec![alone(letter)], ink: mirrored(ink), base, entry: None, exit: None, right_pad: 0, left_pad: 0,
            cost: FONT_COST, from_font: true, tests: Vec::new(),
        });
        self.from_font.insert(letter, self.samples.len() - 1);
        self.samples.len() - 1
    }
}

pub fn alone(letter: char) -> Letter {
    Letter { first: letter, alef: None, joined_right: false, joined_left: false }
}

pub fn mirrored<T: Copy + Default>(mut ink: Grid<T>) -> Grid<T> {
    let width = ink.width.max(1);
    ink.data.chunks_exact_mut(width).for_each(<[T]>::reverse);
    ink
}

/// Copy the ink of the letters `first` to `last` of a word, mirrored. `owner` is the word's, `level` the writing line in every
/// column. None if a letter has no ink: then the reader and the cuts disagree.
pub fn take_sample(ink: &Grid<f32>, word: &CutWord, owner: &Grid<u8>, level: &[f64], first: usize, last: usize) -> Option<Sample> {
    let mut own = word.boxes[first]?;
    for area in &word.boxes[first + 1..=last] {
        let area = (*area)?;
        own = [own[0].min(area[0]), own[1].max(area[1]), own[2].min(area[2]), own[3].max(area[3])];
    }
    let [row, last_row, column, last_column] = own.map(|v| v as i64);
    let before = if first > 0 { word.joints[first - 1] } else { None };
    let after = word.joints.get(last).copied().flatten();
    let (top, bottom) = ((row - 2).max(0), (last_row + 2).min(owner.height as i64));
    let left_edge = before.map_or(column - 2, |joint| joint.column);
    let right_edge = after.map_or(last_column + 2, |joint| joint.column);
    let (left, right) = (left_edge.min(column - 2), right_edge.max(last_column + 2));
    // One pixel more on each side, because the ink of a neighbour there has a rim too.
    let part = |passes: &dyn Fn(usize) -> bool| {
        let mut mask = Grid::<u8>::new((bottom - top + 2) as usize, (right - left + 2) as usize);
        for y in (top - 1).max(0)..(bottom + 1).min(owner.height as i64) {
            for x in (left - 1).max(0)..(right + 1).min(owner.width as i64) {
                mask[((y - top + 1) as usize, (x - left + 1) as usize)] = passes(owner[(y as usize, x as usize)] as usize) as u8;
            }
        }
        mask
    };
    let is_own = |letter: usize| letter > first && letter <= last + 1;
    let keep = part(&is_own);
    let (mut rim, mut others) = (keep.clone(), part(&|letter| letter > 0 && !is_own(letter)));
    // The soft rim of the kept strokes, but no ink of the neighbours.
    dilate(&mut rim, 5, 5);
    dilate(&mut others, 3, 3);
    let mut out = Grid::<u8>::new((bottom - top) as usize, (right - left) as usize);
    for y in 0..out.height {
        for x in 0..out.width {
            let at = (y + 1, x + 1);
            let column = word.left as i64 + left + x as i64;
            if rim[at] > 0 && (others[at] == 0 || keep[at] > 0) && column >= 0 && column < ink.width as i64 {
                out[(y, x)] = to_byte(ink[(y + top as usize, column as usize)] * 255.0);
            }
        }
    }
    let middle = (word.left as f64 + (left_edge + right_edge) as f64 / 2.0).clamp(0.0, (level.len() - 1) as f64) as usize;
    let edge = |joint: super::cutting::Joint| ((joint.top - top) as f64, (joint.bottom - top) as f64);
    Some(Sample {
        letters: word.text[first..=last].iter().map(|&letter| alone(letter)).collect(),
        ink: mirrored(out), base: level[middle] - top as f64, entry: before.map(edge), exit: after.map(edge),
        right_pad: (left_edge - left).max(0) as usize, left_pad: (right - right_edge).max(0) as usize,
        cost: 0.0, from_font: false, tests: Vec::new(),
    })
}
