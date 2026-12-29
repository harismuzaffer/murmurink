//! Tells where each letter of a known text is, and how readable it is: khatt/handwriting/reader.py once more.
use crate::grid::Grid;
use crate::letters::order_on_paper;
use crate::network::{HEIGHT, Network};
use crate::vision::{enlarge_cubic, resize_by_area};
use std::collections::HashMap;

const STRETCH: f64 = 1.5; // the model was trained on lines widened by this much
const MIN_WIDTH: usize = 384;
const FLATTEST: usize = 28; // width of a line by its height; a flatter strip would become a huge picture

/// Where one character was found. `certainty` is a log-probability: 0 is sure, below -2.5 is lost.
#[derive(Clone, Copy)]
pub struct Found {
    pub left: f64,
    pub right: f64,
    pub certainty: f64,
}

/// Log-probabilities: steps x characters, from left to right.
pub type Scores = Grid<f32>;

pub struct Reader {
    network: Network,
    letters: Vec<Option<char>>, // by the number that the network knows them by
    ids: HashMap<char, usize>,
}

impl Reader {
    /// `letters` holds the characters by their number, from 1 on.
    pub fn new(network: Network, letters: &str) -> Reader {
        let ids: HashMap<char, usize> = letters.chars().enumerate().map(|(i, c)| (c, i + 1)).collect();
        Reader { network, letters: std::iter::once(None).chain(letters.chars().map(Some)).collect(), ids }
    }

    /// The scores of a line, and picture columns per step.
    pub fn scores(&self, ink: &Grid<f32>) -> (Scores, f64) {
        let line = scale_line(ink);
        let (width, columns) = (line.width, ink.width);
        let padded = line.padded(0, 0, 0, width.next_multiple_of(16) - width);
        drop(line);
        let scores = self.network.scores(padded.data, width);
        (Grid::from(scores, width.div_ceil(4), self.network.classes), 4.0 * columns as f64 / width as f64)
    }

    /// The most likely text, without knowing what it should be.
    pub fn read<'a>(&self, scores: impl Iterator<Item = &'a [f32]>) -> String {
        let (mut text, mut before) = (String::new(), usize::MAX);
        for row in scores {
            let best = highest(row);
            if best != before {
                text.extend(self.letters.get(best).copied().flatten());
            }
            before = best;
        }
        text
    }

    /// Model ids; a character the model does not know counts as a space.
    pub fn characters(&self, text: impl Iterator<Item = char>) -> Vec<usize> {
        text.map(|c| self.ids.get(&c).copied().unwrap_or(self.ids[&' '])).collect()
    }

    /// Find every character of the known text in the picture of its line.
    pub fn find(&self, ink: &Grid<f32>, text: &[char]) -> Vec<Found> {
        let (scores, step) = self.scores(ink);
        self.locate(&scores, step, text)
    }

    pub fn locate(&self, scores: &Scores, step: f64, text: &[char]) -> Vec<Found> {
        let mut order = order_in_line(text);
        order.reverse(); // the picture runs left to right
        let ids = self.characters(order.iter().map(|&i| text[i]));
        let rows: Vec<&[f32]> = scores.rows().collect();
        let (spans, path) = best_path(&rows, &ids);
        let mut found = vec![Found { left: 0.0, right: 0.0, certainty: 0.0 }; text.len()];
        for ((&place, &(start, end)), certainty) in order.iter().zip(&spans).zip(certainties(&rows, &ids, &spans, &path)) {
            found[place] = Found { left: start as f64 * step, right: (end + 1) as f64 * step, certainty };
        }
        found
    }
}

/// The place of the highest number, the first one if two are equal.
pub fn highest(row: &[f32]) -> usize {
    row.iter().enumerate().fold((0, f32::NEG_INFINITY), |best, (i, &v)| if v > best.1 { (i, v) } else { best }).0
}

/// Bring a line to the height and stretch the model was trained on.
pub fn scale_line(ink: &Grid<f32>) -> Grid<f32> {
    let missing = (ink.width / FLATTEST).saturating_sub(ink.height);
    let padded;
    let ink = if missing == 0 { ink } else {
        padded = ink.padded(missing / 2, missing - missing / 2, 0, 0);
        &padded
    };
    let width = crate::numbers::round((ink.width * HEIGHT) as f64 / ink.height as f64 * STRETCH) as usize;
    let width = width.max(MIN_WIDTH);
    let mut line = if ink.height > HEIGHT { resize_by_area(ink, HEIGHT, width) } else { enlarge_cubic(ink, HEIGHT, width) };
    line.data.iter_mut().for_each(|v| *v = v.clamp(0.0, 1.0));
    line
}

/// Position in the text of each character, from the right edge of the line to the left.
fn order_in_line(text: &[char]) -> Vec<usize> {
    let (mut order, mut start) = (Vec::new(), 0);
    for word in text.split(|&c| c == ' ') {
        order.extend(order_on_paper(word).iter().map(|i| start + i));
        start += word.len();
        if start < text.len() {
            order.push(start); // the space
        }
        start += 1;
    }
    order
}

/// Most likely way to read `ids` (CTC): first and last step of each, and log-probability per step.
pub fn best_path(rows: &[&[f32]], ids: &[usize]) -> (Vec<(usize, usize)>, Vec<f32>) {
    let states = 2 * ids.len() + 1; // a blank before, between and after the characters
    let id = |state: usize| if state % 2 == 1 { ids[state / 2] } else { 0 };
    // The blank between two equal characters cannot be skipped.
    let can_skip = |state: usize| state % 2 == 1 && state >= 3 && id(state) != id(state - 2);
    let mut best = vec![f64::NEG_INFINITY; states];
    (0..states.min(2)).for_each(|state| best[state] = rows[0][id(state)] as f64);
    let line = states.div_ceil(4); // four choices fit into a byte; a page with a long text has many millions
    let mut back = vec![0u8; rows.len() * line];
    for (t, row) in rows.iter().enumerate().skip(1) {
        // From the end, so that the states before are still those of the last step.
        for state in (0..states).rev() {
            let (mut value, mut came) = (best[state], 0);
            if state >= 1 && best[state - 1] > value {
                (value, came) = (best[state - 1], 1);
            }
            if can_skip(state) && best[state - 2] > value {
                (value, came) = (best[state - 2], 2);
            }
            best[state] = value + row[id(state)] as f64;
            back[t * line + state / 4] |= came << (state % 4 * 2);
        }
    }
    let mut state = if best[states - 1] > best[states - 2] { states - 1 } else { states - 2 };
    let (mut spans, mut path) = (vec![None; ids.len()], vec![0f32; rows.len()]);
    for t in (0..rows.len()).rev() {
        path[t] = rows[t][id(state)];
        if state % 2 == 1 {
            let span = spans[state / 2].get_or_insert((t, t));
            span.0 = t;
        }
        state = state.saturating_sub((back[t * line + state / 4] >> (state % 4 * 2) & 3) as usize);
    }
    (spans.into_iter().map(|span| span.unwrap_or((0, 0))).collect(), path)
}

/// How well each character was read, counting unexpected extra ink around it.
fn certainties(rows: &[&[f32]], ids: &[usize], spans: &[(usize, usize)], path: &[f32]) -> Vec<f64> {
    let middles: Vec<usize> = spans.iter().map(|(start, end)| (start + end) / 2).collect();
    let mut edges = vec![0];
    edges.extend(middles.windows(2).map(|pair| (pair[0] + pair[1]) / 2));
    edges.push(rows.len() - 1);
    spans.iter().enumerate().map(|(k, &(start, end))| {
        let own = rows[start..=end].iter().map(|row| row[ids[k]]).fold(f32::NEG_INFINITY, f32::max) as f64;
        // Borders between letters are naturally a little unsure, hence the allowance of 1.
        let (low, high) = (edges[k].min(edges[k + 1]), edges[k].max(edges[k + 1]));
        let around = path[low..=high].iter().copied().fold(f32::INFINITY, f32::min) as f64 + 1.0;
        own.min(around).min(0.0).max(-20.0)
    }).collect()
}
