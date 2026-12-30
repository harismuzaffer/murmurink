//! Samples: pieces of ink that stand for one or more letters, and the hand that keeps them. khatt/handwriting/samples.py
//! once more.
use crate::cutting::INK;
use crate::font::BaseFont;
use crate::grid::Grid;
use crate::letters::{Language, Letter, Side};
use crate::numbers::{percentile, round};
use crate::vision::runs_in;
use std::collections::HashMap;

const FONT_COST: f64 = 3.0; // how much readability the writer's own ink may lose before the base font steps in
const URDU_FONT_COST: f64 = 2.0; // Urdu letters are harder to cut, and a tidy letter of the font is better than a wrong one

/// Top and bottom row of a joining stroke.
pub type Edge = (f64, f64);

/// Ink of one letter, or of a run of joined letters. Rows count from the top of `ink`.
#[derive(Clone)]
pub struct Sample {
    pub letters: Vec<Letter>,
    pub ink: Grid<u8>, // 0 to 255, as it is saved
    pub base: f64, // row of the writing line
    pub entry: Option<Edge>, // joining stroke at the right edge
    pub exit: Option<Edge>, // joining stroke at the left edge
    pub right_pad: usize, // columns that hang past the joint, such as dots
    pub left_pad: usize,
    pub cost: f64, // how doubtful it is that this sample is clean and readable
    pub from_font: bool,
    pub tests: Vec<f64>, // reader certainties while learning
}

pub fn is_ink(v: u8) -> bool {
    v as f32 / 255.0 > INK
}

/// What to avoid in one word, so that the reader finds all of its letters.
#[derive(Clone, Default)]
pub struct Repair {
    pub samples: Vec<usize>,
    pub letters: Vec<Letter>, // to be taken from the base font
}

/// Everything needed to write like one person.
pub struct Hand {
    pub language: Language, // what it writes
    pub stroke: f64, // pen width in pixels
    pub line_height: f64,
    pub darkness: f64, // grey level of the ink
    pub font_size: (f64, f64), // width and height of the writer's letters relative to the base font
    pub letter_gaps: Gaps, // sideways room between groups
    pub word_gaps: Gaps, // and between words
    pub sway: f64, // how far words stray from a straight line, in pixels
    pub samples: Vec<Sample>, // all of them; elsewhere they are known by their place here
    pub order: Vec<Vec<Letter>>, // the letters of which there are samples, in the order in which they came
    pub options: HashMap<Vec<Letter>, Vec<usize>>,
    pub repairs: Vec<(String, Repair)>,
}

pub struct Gaps {
    pub all: Vec<f64>,
    pub usual: (f64, f64), // from and to
}

impl Gaps {
    /// Room as this writer leaves it, or `otherwise` if the page tells too little.
    pub fn new(all: Vec<f64>, otherwise: f64) -> Gaps {
        let usual = if all.len() < 4 { (otherwise, otherwise) } else { (percentile(&all, 35.0), percentile(&all, 65.0)) };
        Gaps { all, usual }
    }
}

impl Hand {
    /// Gives letters their place in the order, before there is a sample of them.
    pub fn expect(&mut self, letters: &[Letter]) {
        if !self.options.contains_key(letters) {
            self.order.push(letters.to_vec());
            self.options.insert(letters.to_vec(), Vec::new());
        }
    }

    pub fn add(&mut self, letters: &[Letter], sample: Sample) {
        self.expect(letters);
        self.options.entry(letters.to_vec()).or_default().push(self.samples.len());
        self.samples.push(sample);
    }

    /// Samples for exactly these letters. A single letter always has at least the base font's.
    pub fn options(&mut self, letters: &[Letter], font: &BaseFont) -> &[usize] {
        if letters.len() == 1 && !self.options.contains_key(letters) {
            let sample = self.font_sample(letters[0], font);
            self.add(letters, sample);
        }
        self.options.get(letters).map_or(&[], Vec::as_slice)
    }

    /// The base font's letter in the writer's size and pen width.
    pub fn font_sample(&self, letter: Letter, font: &BaseFont) -> Sample {
        let (mut ink, base) = font.draw(&letter, self.font_size, self.stroke);
        let solid = ink.map(|v| (v as f32 / 255.0 > 0.5) as u8);
        let rows = |from: f64, to: f64| (from as i64).max(0) as usize..((to as i64).max(0) as usize).min(ink.height);
        // Joints sit on the writing line; higher parts, such as the arm of a kaf, may reach further out.
        let band = rows(base - 2.5 * self.stroke, base + 1.5 * self.stroke);
        let columns: Vec<usize> = (0..ink.width).filter(|&x| band.clone().any(|y| solid[(y, x)] > 0)).collect();
        let near = rows(base - 3.0 * self.stroke, base + 2.0 * self.stroke);
        let half = (self.stroke / 2.0) as usize;
        let (width, mut entry, mut exit, mut right_pad, mut left_pad) = (ink.width, None, None, 0, 0);
        if let (Some(&first), Some(&last)) = (columns.first(), columns.last()) {
            if letter.joined_right {
                let cut = last.saturating_sub(half).max(2);
                entry = joint_at(&solid, cut - 2, cut, base);
                near.clone().for_each(|y| ink.row_mut(y)[cut..].fill(0)); // opens the round end of the pen stroke
                right_pad = width - cut;
            }
            if letter.joined_left {
                let cut = first + half;
                exit = joint_at(&solid, cut, cut + 2, base);
                near.for_each(|y| ink.row_mut(y)[..cut].fill(0));
                left_pad = cut;
            }
        }
        let cost = match self.language { Language::Arabic => FONT_COST, Language::Urdu => URDU_FONT_COST };
        Sample { letters: vec![letter], ink, base, entry, exit, right_pad, left_pad, cost, from_font: true, tests: Vec::new() }
    }
}

/// Top and bottom of the joining stroke in some columns: the run of ink nearest to the writing line.
pub fn joint_at(solid: &Grid<u8>, from: usize, to: usize, base: f64) -> Option<Edge> {
    let rows: Vec<u8> = solid.rows().map(|row| row[from.min(row.len())..to.min(row.len())].iter().any(|&v| v > 0) as u8).collect();
    let away = |run: &(usize, usize)| ((run.0 + run.1 - 1) as f64 / 2.0 - base).abs();
    let (top, bottom) = runs_in(&rows).into_iter().min_by(|a, b| away(a).total_cmp(&away(b)))?;
    Some((top as f64, bottom as f64))
}

/// Dots or a hamza that can be put on another letter of the same family.
#[derive(Clone)]
pub struct Mark {
    pub ink: Grid<u8>,
    pub gap: f64, // distance to the letter body
    pub shift: f64, // sideways, from the middle of the body
    pub side: Side,
}

/// A letter made from a dotless body and dots found elsewhere on the page.
pub fn with_mark(body: &Sample, letter: Letter, marks: &[Mark], stroke: f64) -> Option<Sample> {
    let bare = Sample { letters: vec![letter], tests: Vec::new(), from_font: false, ..body.clone() };
    let Some((side, _)) = letter.mark() else { return Some(bare) };
    let mut fitting: Vec<&Mark> = marks.iter().filter(|mark| mark.side == side).collect();
    if fitting.is_empty() {
        fitting = marks.iter().collect();
    }
    if fitting.is_empty() {
        return None;
    }
    let mark = fitting[letter.alef.unwrap_or(letter.first) as usize % fitting.len().min(3)];
    let [top, bottom, left, right] = body.ink.bounds(is_ink)?;
    let (height, width) = (mark.ink.height as i64, mark.ink.width as i64);
    let gap = mark.gap.clamp(0.5 * stroke, 2.0 * stroke);
    let middle = (left + right - 1) as f64 / 2.0;
    let x = round(middle + mark.shift.clamp(-2.0 * stroke, 2.0 * stroke) - width as f64 / 2.0);
    let y = match side {
        Side::Above => round(top as f64 - gap - height as f64 + 2.0),
        Side::Below => round((bottom - 1) as f64 + gap - 2.0),
    };
    let room = |v: i64| v.max(0) as usize;
    let (up, before) = (room(-y), room(-x));
    let (down, after) = (room(y + height - body.ink.height as i64), room(x + width - body.ink.width as i64));
    let mut ink = body.ink.padded(up, down, before, after);
    let (y, x) = ((y + up as i64) as usize, (x + before as i64) as usize);
    for (row, dots) in mark.ink.rows().enumerate() {
        ink.row_mut(y + row)[x..x + dots.len()].iter_mut().zip(dots).for_each(|(v, &dot)| *v = dot.max(*v));
    }
    let moved = |edge: Option<Edge>| edge.map(|(top, bottom)| (top + up as f64, bottom + up as f64));
    Some(Sample {
        ink, base: body.base + up as f64, entry: moved(body.entry), exit: moved(body.exit),
        right_pad: body.right_pad + after, left_pad: body.left_pad + before, ..bare
    })
}

/// Smallest sideways distance between two shapes, looking a little up and down. For each row: the first column of the
/// right shape, and the last one of the left shape.
pub fn side_gap(right: &[Option<i64>], left: &[Option<i64>], stroke: f64) -> Option<i64> {
    let reach = ((3.0 * stroke) as usize | 1) / 2;
    left.iter().enumerate().filter_map(|(row, left)| {
        let near = &right[row.saturating_sub(reach)..(row + reach + 1).min(right.len())];
        Some(near.iter().flatten().min()? - (*left)?)
    }).min()
}
