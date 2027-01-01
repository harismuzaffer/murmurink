//! Write words with a hand's samples: murmurink/handwriting/drawing.py once more, as far as learning needs it. The page draws
//! with web/engine/ink/ instead.
use crate::cutting::INK;
use crate::font::BaseFont;
use crate::grid::Grid;
use crate::letters::{Letter, as_drawn, is_letter_or_number, split_groups};
use crate::numbers::{Random, crc32, round};
use crate::samples::{Gaps, Hand, Repair, Sample, side_gap};
use crate::vision::{move_rows, warp};

const SIZE_CHANGE: f64 = 0.03; // share of the size
const SLANT_CHANGE: f64 = 0.035; // sideways shift per pixel of height, about 2 degrees
const NARROW: f64 = 8.0; // letters up to this many pen widths, such as an alef with its foot
const FAINT: f32 = 0.02; // paler ink cannot be seen
pub const KEPT_PATHS: usize = 6; // cheapest beginnings that are followed while choosing samples

/// A piece of drawn ink, its writing line, and the samples it was made of in drawing order.
pub struct Drawing {
    pub ink: Grid<f32>,
    pub base: f64,
    pub samples: Vec<usize>,
}

pub struct Placed {
    pub ink: Grid<f32>,
    pub x: i64,
    pub base: f64,
}

/// Draw a word. `practising` spreads the use evenly over all samples, so that the reader can test each of them.
pub fn draw_word(hand: &mut Hand, font: &BaseFont, word: &[char], seed: usize, repair: &Repair, practising: bool) -> Drawing {
    let text: String = word.iter().collect();
    let mut chance = Random::new(crc32(format!("{text}|{seed}").as_bytes()));
    let (mut placed, mut used) = (Vec::<Placed>::new(), Vec::new());
    for letters in split_groups(&as_drawn(word), hand.language) {
        let samples = choose_samples(hand, font, &letters, &mut chance, repair, practising);
        let (ink, base) = join(samples.iter().map(|&s| &hand.samples[s]), hand.stroke);
        used.extend(samples);
        let (ink, base) = vary(ink, base, &mut chance);
        let mut x = 0;
        if let Some(before) = placed.last() {
            x = left_of(before, &ink, base, gap(&hand.letter_gaps, &mut chance), hand.stroke);
            if !is_letter_or_number(letters[0].first) && letters[0].first != 'ء' {
                // Punctuation must not slide under the tail of the letter before it.
                x = x.min(before.x - ink.width as i64);
            }
        }
        placed.push(Placed { ink, x, base });
    }
    let (ink, base) = paste(&placed);
    Drawing { ink, base, samples: used }
}

/// Room between two groups or two words, as this writer leaves it.
pub fn gap(gaps: &Gaps, chance: &mut Random) -> f64 {
    if gaps.all.len() < 4 { gaps.usual.0 } else { chance.uniform(gaps.usual.0, gaps.usual.1) }
}

/// Cheapest way to cover the group: few joints, clean samples, joints that fit (dynamic programming).
fn choose_samples(hand: &mut Hand, font: &BaseFont, letters: &[Letter], chance: &mut Random, repair: &Repair, practising: bool) -> Vec<usize> {
    #[derive(Clone, Copy)]
    struct Path { cost: f64, sample: Option<usize>, before: usize }
    let mut all = vec![Path { cost: 0.0, sample: None, before: 0 }];
    let mut ending: Vec<Vec<usize>> = vec![Vec::new(); letters.len() + 1]; // the paths that end at each position
    ending[0].push(0);
    for start in 0..letters.len() {
        for end in start + 1..=letters.len() {
            for number in hand.options(&letters[start..end], font).to_vec() {
                let sample = &hand.samples[number];
                let doubt = chance.uniform(0.0, 0.5);
                let mut own = if practising { 1.0 + 0.5 * sample.cost + 1.5 * sample.tests.len() as f64 } else { 1.0 + sample.cost + doubt };
                if repair.samples.contains(&number) {
                    own += 5.0;
                }
                if !sample.from_font && sample.letters.iter().any(|letter| repair.letters.contains(letter)) {
                    own += 9.0;
                }
                let options = ending[start].iter().map(|&before| {
                    let right = all[before].sample.map(|s| &hand.samples[s]);
                    Path { cost: all[before].cost + own + joint_cost(right, sample, hand.stroke), sample: Some(number), before }
                });
                if let Some(best) = options.min_by(|a, b| a.cost.total_cmp(&b.cost)) {
                    ending[end].push(all.len());
                    all.push(best);
                }
            }
        }
        ending[start + 1].sort_by(|&a, &b| all[a].cost.total_cmp(&all[b].cost));
        ending[start + 1].truncate(KEPT_PATHS);
    }
    let mut chosen = Vec::new();
    let mut path = all[ending[letters.len()][0]];
    while let Some(sample) = path.sample {
        chosen.push(sample);
        path = all[path.before];
    }
    chosen.reverse();
    chosen
}

/// Change size and slant a little, so that the same letters do not look like copies.
pub fn vary(ink: Grid<f32>, base: f64, chance: &mut Random) -> (Grid<f32>, f64) {
    let wide = 1.0 + chance.uniform(-SIZE_CHANGE, SIZE_CHANGE);
    let tall = 1.0 + chance.uniform(-SIZE_CHANGE, SIZE_CHANGE);
    let slant = chance.uniform(-SLANT_CHANGE, SLANT_CHANGE);
    // Leaning moves the top one way and the bottom the other, so both sides need room.
    let side = (slant.abs() * ink.height as f64).ceil() + 1.0;
    let width = (ink.width as f64 * wide).ceil() as usize + 2 * side as usize;
    let height = (ink.height as f64 * tall).ceil() as usize + 1;
    let matrix = [wide, slant, side - slant * base, 0.0, tall, 0.0].map(|v| v as f32 as f64);
    let varied = warp(&ink, matrix, height, width);
    let seen = varied.columns_with(|v| v > FAINT);
    let (Some(first), Some(last)) = (seen.iter().position(|&v| v), seen.iter().rposition(|&v| v)) else { return (ink, base) };
    // The empty sides would count as room between letters.
    (varied.part(0, height, first, last + 1), base * tall)
}

/// How badly two joining strokes fit: difference in height and in thickness.
pub fn joint_cost(right: Option<&Sample>, left: &Sample, stroke: f64) -> f64 {
    let Some((right, exit)) = right.and_then(|right| Some((right, right.exit?))) else { return 0.0 };
    let Some(entry) = left.entry else { return 0.0 };
    let rise = ((exit.0 + exit.1) / 2.0 - right.base) - ((entry.0 + entry.1) / 2.0 - left.base);
    let thickness = (exit.1 - exit.0) - (entry.1 - entry.0);
    0.25 * rise.abs() / stroke + 0.3 * thickness.abs() / stroke
}

/// Draw samples as one connected group, from right to left.
pub fn join<'a>(samples: impl Iterator<Item = &'a Sample>, stroke: f64) -> (Grid<f32>, f64) {
    let (mut placed, mut x, mut before) = (Vec::new(), 0, None);
    for sample in samples {
        let (ink, base) = bend_to(before, sample, stroke);
        x -= ink.width as i64 - sample.right_pad as i64;
        placed.push(Placed { ink, x, base });
        x += sample.left_pad as i64;
        before = Some(sample);
    }
    paste(&placed)
}

/// Slide and taper the start of a sample so that its joining stroke continues the one before.
fn bend_to(before: Option<&Sample>, sample: &Sample, stroke: f64) -> (Grid<f32>, f64) {
    let ink = sample.ink.map(|v| v as f32 / 255.0);
    let Some(((top, bottom), entry)) = before.and_then(|before| {
        let row = |row: f64| row - before.base + sample.base;
        before.exit.map(|(top, bottom)| (row(top), row(bottom))).zip(sample.entry)
    }) else { return (ink, sample.base) };
    let shift = (top + bottom) / 2.0 - (entry.0 + entry.1) / 2.0;
    let ratio = ((bottom - top) / (entry.1 - entry.0).max(1.0)).clamp(0.6, 1.6);
    // Extra rows, or tails that move would be cut off flat.
    let pad = (shift.abs() + stroke) as usize + 2;
    let ink = ink.padded(pad, pad, 0, 0);
    let edge = ink.width as f64 - sample.right_pad as f64;
    // Bending would tear a hamza above an alef, so the letter moves as a whole. Not with a joint on its left, which must
    // stay where the next letter expects it.
    let moves_whole = edge < NARROW * stroke && sample.exit.is_none();
    let middle = (entry.0 + entry.1) / 2.0 + pad as f64;
    let mut rows = Grid::new(ink.height, ink.width);
    for x in 0..ink.width {
        let distance = (edge - 1.0 - x as f64).max(0.0);
        let near = (1.0 - distance / (2.0 * stroke).max(0.5 * edge)).clamp(0.0, 1.0);
        let blend = if moves_whole { 1.0 } else { near * near * (3.0 - 2.0 * near) };
        let taper = if moves_whole { 1.0 } else { (1.0 - distance / (2.5 * stroke)).clamp(0.0, 1.0) };
        let scale = 1.0 + (ratio - 1.0) * taper;
        // Only the joint gets thicker or thinner; what is above and below it keeps its shape.
        for y in 0..ink.height {
            let from_middle = y as f64 - middle - shift * blend;
            let at_joint = from_middle.clamp(-1.5 * stroke, 1.5 * stroke);
            rows[(y, x)] = (middle + from_middle + at_joint * (1.0 / scale - 1.0)) as f32;
        }
    }
    (move_rows(&ink, &rows), sample.base + pad as f64)
}

/// Column for `ink` so that it sits `room` pixels to the left of the shape before it.
pub fn left_of(before: &Placed, ink: &Grid<f32>, base: f64, room: f64, stroke: f64) -> i64 {
    let top = before.base.max(base) as i64 + 1;
    let height = top + (before.ink.height as f64 - before.base).max(ink.height as f64 - base) as i64 + 2;
    let mut right = vec![None; height as usize];
    let mut left = right.clone();
    for (y, row) in before.ink.rows().enumerate() {
        right[(top as f64 - before.base) as usize + y] = row.iter().position(|&v| v > INK).map(|x| x as i64);
    }
    for (y, row) in ink.rows().enumerate() {
        left[(top as f64 - base) as usize + y] = row.iter().rposition(|&v| v > INK).map(|x| x as i64);
    }
    let (x, width) = (before.x as f64, ink.width as f64);
    let Some(distance) = side_gap(&right, &left, stroke) else { return round(x - room - width) };
    // Letters may tuck under each other, but by no more than half of the smaller one.
    let limit = x - width + 0.5 * width.min(before.ink.width as f64);
    round((x + distance as f64 - room).min(limit))
}

/// Merge shapes on one writing line into one picture.
pub fn paste(placed: &[Placed]) -> (Grid<f32>, f64) {
    let left = placed.iter().map(|p| p.x).min().unwrap_or(0);
    let right = placed.iter().map(|p| p.x + p.ink.width as i64).max().unwrap_or(1);
    let base = placed.iter().map(|p| round(p.base)).max().unwrap_or(0);
    let below = placed.iter().map(|p| p.ink.height as i64 - round(p.base)).max().unwrap_or(1).max(1);
    let mut canvas = Grid::<f32>::new((base + below) as usize, (right - left) as usize);
    for p in placed {
        let (x, top) = ((p.x - left) as usize, (base - round(p.base)) as usize);
        for (y, row) in p.ink.rows().enumerate() {
            canvas.row_mut(top + y)[x..x + row.len()].iter_mut().zip(row).for_each(|(v, &ink)| *v = v.max(ink));
        }
    }
    (canvas, base as f64)
}
