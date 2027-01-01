//! From a photo or scan of a page to one clean ink picture per written line: murmurink/handwriting/page.py once more, where
//! the reasons for the numbers are. Large pictures are given up as soon as possible, because a phone has little memory.
use crate::grid::{Grid, Sparse};
use crate::numbers::{interpolate, median, median_f32, percentile, round, sum};
use crate::threads::leave_if_stopped;
use crate::vision::*;

pub const LONG_SIDE: usize = 2800;
const SOLID: f32 = 0.5; // ink level that is certainly inside a stroke
pub const PALE: f32 = 0.3; // ink level of the soft edge of a stroke
const TABLE: f32 = 0.55;
const PAPER_SCALE: usize = 4;
const SEARCH_STEP: usize = 4;
const FOLLOW_STEP: usize = 2;
const MIN_CONTRAST: f64 = 0.12;
const MARGIN: usize = 2; // paper around a line

/// A straightened page without its paper.
pub struct InkPage {
    pub ink: Grid<f32>, // 0 for paper, 1 for typical ink
    pub stroke: f64, // pen width in pixels
    pub darkness: f64, // grey level of the ink on white paper, 0 to 255
}

/// First column, and the row in each column from there.
type Rule = (usize, Vec<f64>);

/// Takes the grey rows of a photo one after the other and shrinks them on the way.
pub struct Intake {
    shrinker: Option<Shrinker>, // None if the photo is small enough
    halves_up: bool,
    grey: Grid<u8>,
    rows: usize,
}

impl Intake {
    pub fn new(height: usize, width: usize) -> Intake {
        let scale = LONG_SIDE as f64 / height.max(width) as f64;
        if scale >= 1.0 {
            return Intake { shrinker: None, halves_up: false, grey: Grid::new(height, width), rows: 0 };
        }
        let size = |side: usize| round(side as f64 * scale) as usize;
        let to = (size(height), size(width));
        let shrinker = Shrinker::new((height, width), to, (1.0 / scale, 1.0 / scale));
        // OpenCV has a program of its own for halving, which rounds halves up instead of to the even neighbour.
        Intake { shrinker: Some(shrinker), halves_up: scale == 0.5, grey: Grid::new(to.0, to.1), rows: 0 }
    }

    pub fn add(&mut self, row: &[u8]) {
        let Intake { shrinker, halves_up, grey, rows } = self;
        match shrinker {
            None => grey.row_mut(*rows).copy_from_slice(row),
            Some(shrinker) => shrinker.add(row, |y, line| {
                for (out, &v) in grey.row_mut(y).iter_mut().zip(line) {
                    *out = if *halves_up { (v + 0.5) as u8 } else { to_byte(v) };
                }
            }),
        }
        *rows += 1;
    }

    pub fn finished(self) -> Grid<u8> {
        self.grey
    }
}

/// Remove paper, shadows, ruled lines and crossed-out words. None if the page has no ink. Takes a page of at most
/// `LONG_SIDE` pixels.
pub fn read_page(grey: Grid<u8>) -> Option<InkPage> {
    let mut ink = darkness_of(&grey);
    leave_if_stopped();
    drop(grey);
    let mut counts = [0u64; 256];
    ink.data.iter().for_each(|&v| counts[(v * 255.0) as u8 as usize] += 1);
    let level = (best_split(&counts) as f64 / 255.0).max(MIN_CONTRAST);
    let written: Vec<f32> = ink.data.iter().copied().filter(|&v| v > level as f32).collect();
    if (written.len() as f64 / ink.data.len() as f64) < 0.0005 {
        return None;
    }
    let typical = median_f32(written);
    let dark = ink.map(|v| to_byte(v * 255.0));
    // Paper noise goes to 0 and typical ink to 1; the soft edges of strokes stay soft.
    let (low, range) = ((0.45 * level) as f32, typical - (0.45 * level) as f32);
    ink.data.iter_mut().for_each(|v| *v = ((*v - low) / range).clamp(0.0, 1.0));
    let stroke = stroke_width(&ink);
    leave_if_stopped();
    let stroke = erase_ruled_lines(&mut ink, stroke);
    leave_if_stopped();
    erase_crossed_out(&mut ink, stroke);
    leave_if_stopped();
    erase_specks_and_folds(&mut ink, stroke);
    if (ink.data.iter().filter(|&&v| v > SOLID).count() as f64 / ink.data.len() as f64) < 0.0005 {
        return None; // nothing but rules or dirt
    }
    leave_if_stopped();
    let mut inside = ink.map(|v| (v > SOLID) as u8);
    erode(&mut inside, 3, 3);
    let levels: Vec<f64> = dark.data.iter().zip(&inside.data).filter(|(_, inside)| **inside > 0).map(|(&v, _)| v as f64).collect();
    let darkness = if levels.is_empty() { (255.0 * (1.0 - typical)) as f64 } else { 255.0 - median(&levels) };
    drop((dark, inside, levels));
    leave_if_stopped();
    Some(InkPage { ink: straighten(ink), stroke, darkness })
}

/// How much darker than the paper around it each pixel is: 0 for paper, 1 for black.
fn darkness_of(grey: &Grid<u8>) -> Grid<f32> {
    let (height, width) = (grey.height, grey.width);
    let small_size = ((height / PAPER_SCALE).max(1), (width / PAPER_SCALE).max(1));
    let small = shrink(grey, small_size.0, small_size.1, scale_to((height, width), small_size));
    let size = (height.min(width) / 20).max(15);
    let kernel = round(size as f64 / PAPER_SCALE as f64).max(3) as usize | 1;
    let mut small = small.map(to_byte);
    dilate(&mut small, kernel, kernel);
    erode(&mut small, kernel, kernel);
    let mut paper = small.map(|v| v as f32);
    let inside = surroundings(&paper).map(|outside| if outside { 0f32 } else { 1.0 });
    // Blurred without the table, whose dark edge would otherwise look like ink.
    let sigma = size as f64 / 2.0 / PAPER_SCALE as f64;
    let weight = blur(&inside, sigma, sigma);
    paper.data.iter_mut().zip(&inside.data).for_each(|(v, inside)| *v *= inside);
    let mut paper = blur(&paper, sigma, sigma);
    paper.data.iter_mut().zip(&weight.data).for_each(|(v, weight)| *v = (*v / weight.max(1e-3)).max(1.0));
    let mut dark = Grid::new(height, width);
    let enlarger = Enlarger::new(&paper, height, width);
    let (rows, columns) = (nearest(inside.height, height), nearest(inside.width, width));
    let mut line = vec![0f32; width];
    for y in 0..height {
        enlarger.row(y, &mut line);
        let inside = inside.row(rows[y]);
        for (x, out) in dark.row_mut(y).iter_mut().enumerate() {
            *out = (1.0 - grey.data[y * width + x] as f32 / line[x]).clamp(0.0, 1.0) * inside[columns[x]];
        }
    }
    dark
}

/// The table or floor around the sheet: areas along the border, far darker than the paper beside them.
fn surroundings(paper: &Grid<f32>) -> Grid<bool> {
    let (height, width) = (paper.height, paper.width);
    let scale = 300.0 / height.max(width) as f64;
    let size = |side: usize| round(side as f64 * scale) as usize;
    let mut dark = resized(paper, size(height), size(width), (1.0 / scale, 1.0 / scale));
    let mut brightest_near = dark.clone();
    dilate(&mut brightest_near, 61, 61);
    dark.data.iter_mut().zip(&brightest_near.data).for_each(|(v, near)| *v = (*v < TABLE * near) as u8 as f32);
    keep_touching_border(&mut dark);
    if dark.data.iter().all(|&v| v == 0.0) {
        return Grid::new(height, width);
    }
    // What the dark rim cuts off from the sheet is also table.
    let (labels, stats) = pieces(&dark, |v| v == 0.0, false);
    let sheet = largest(&stats).unwrap_or(0) as i32;
    let mut outside = labels.map(|label| (label != sheet) as u8);
    dilate(&mut outside, 5, 5); // the blurred edge itself
    let (rows, columns) = (nearest(outside.height, height), nearest(outside.width, width));
    let mut large = Grid::new(height, width);
    for y in 0..height {
        for x in 0..width {
            large[(y, x)] = outside[(rows[y], columns[x])] > 0;
        }
    }
    large
}

/// Another size. A page is hardly ever so small that this enlarges it.
fn resized(picture: &Grid<f32>, height: usize, width: usize, scale: (f64, f64)) -> Grid<f32> {
    if scale.0 >= 1.0 { shrink(picture, height, width, scale) } else { resize_by_area(picture, height, width) }
}

/// Only those areas of a mask that reach the border of the picture.
fn keep_touching_border(mask: &mut Grid<f32>) {
    let (labels, stats) = pieces(mask, |v| v > 0.0, false);
    let (height, width) = (mask.height as i32, mask.width as i32);
    let touches = |&[left, top, wide, high, _]: &Piece| left == 0 || top == 0 || left + wide == width || top + high == height;
    let kept: Vec<bool> = stats.iter().map(touches).collect();
    mask.data.iter_mut().zip(&labels.data).for_each(|(v, &label)| *v = (label > 0 && kept[label as usize]) as u8 as f32);
}

/// Typical pen width in pixels.
fn stroke_width(ink: &Grid<f32>) -> f64 {
    let distance = distance_inside(&ink.map(|v| (v > SOLID) as u8));
    let mut ridge = Vec::new();
    for y in 0..ink.height {
        for x in 0..ink.width {
            let own = distance[(y, x)];
            let is_peak = || (y.max(1) - 1..(y + 2).min(ink.height)).all(|row| {
                distance.row(row)[x.max(1) - 1..(x + 2).min(ink.width)].iter().all(|&v| v <= own)
            });
            if own > 0.0 && is_peak() {
                ridge.push(own);
            }
        }
    }
    if ridge.is_empty() { 3.0 } else { (2.0 * median_f32(ridge)) as f64 }
}

// ---------- ruled lines ----------
/// Take printed lines, margins and frames off the page, but leave the writing that crosses them. Returns the width of
/// the pen alone.
fn erase_ruled_lines(ink: &mut Grid<f32>, stroke: f64) -> f64 {
    let (height, width) = (ink.height, ink.width);
    let found = find_both_ways(ink, stroke);
    let (mut rules, mut pen) = (Grid::<u8>::new(height, width), stroke);
    if !found[0].is_empty() || !found[1].is_empty() {
        let mut trial = ink.clone();
        erase_both_ways(&mut trial, &found, stroke);
        pen = stroke.max(stroke_width(&trial));
        drop(trial);
        rules = erase_both_ways(ink, &found, pen);
        let mut near = rules.map(|v| (v > 0) as u8);
        dilate(&mut near, 5, 5);
        // Rounds off the notches that are left on the letters.
        let near = (0..near.data.len()).filter(|&at| near.data[at] > 0);
        let rounded: Vec<(usize, f32)> = near.map(|at| (at, middle_of_nine(ink, at / width, at % width))).collect();
        rounded.iter().for_each(|&(at, v)| ink.data[at] = v);
    }
    let (labels, stats) = pieces(ink, |v| v > PALE, true);
    let (mut on_rules, mut on_crossings) = (vec![0usize; stats.len()], vec![false; stats.len()]);
    for (&label, &count) in labels.data.iter().zip(&rules.data) {
        on_rules[label as usize] += (count > 0) as usize;
        on_crossings[label as usize] |= count == 2;
    }
    let unwanted: Vec<bool> = stats.iter().enumerate().map(|(label, &[_, _, wide, high, area])| {
        let crumb = on_rules[label] as f64 > 0.9 * area as f64;
        // Where two rules cross, each looks like a stroke that crosses the other.
        let crossing = on_crossings[label] && (wide.max(high) as f64) < 4.0 * stroke;
        // What is still so tall is the edge of the sheet or of the pages below it.
        let edge = high as usize > height.max(width) / 4 && (wide as usize) < width / 8;
        label > 0 && (crumb || crossing || edge)
    }).collect();
    erase(ink, &labels, &unwanted);
    pen
}

fn erase(ink: &mut Grid<f32>, labels: &Grid<i32>, unwanted: &[bool]) {
    ink.data.iter_mut().zip(&labels.data).filter(|(_, label)| unwanted[**label as usize]).for_each(|(v, _)| *v = 0.0);
}

/// The level rules, and the upright ones as if the page lay on its side.
fn find_both_ways(ink: &Grid<f32>, stroke: f64) -> [Vec<Rule>; 2] {
    let (height, width) = (ink.height, ink.width);
    let straight = (width / 8).max(height / 12);
    let tones = ink.map(|v| to_byte(v * 255.0));
    let level = find_rules(&tones, straight, straight, stroke);
    let turned = tones.turned_over();
    drop(tones);
    [level, find_rules(&turned, straight, height.max(width) / 4, stroke)]
}

/// Erase level and upright rules. Returns how many of them ran through each pixel.
fn erase_both_ways(ink: &mut Grid<f32>, found: &[Vec<Rule>; 2], pen: f64) -> Grid<u8> {
    let mut count = Grid::new(ink.height, ink.width);
    for (upright, rules) in [false, true].into_iter().zip(found) {
        let (height, width) = if upright { (ink.width, ink.height) } else { (ink.height, ink.width) };
        let mut done = Grid::new(height, width);
        for (start, rows) in rules {
            mark_rule(&mut done, *start, rows);
            erase_rule(ink, upright, *start, rows, pen);
        }
        if !rules.is_empty() {
            let done = if upright { done.turned_over() } else { done };
            count.data.iter_mut().zip(&done.data).for_each(|(count, done)| *count += done);
        }
    }
    count
}

/// Note where a rule is, with a little room on both sides.
fn mark_rule(done: &mut Grid<u8>, start: usize, rows: &[f64]) {
    let last = done.height as i64 - 1;
    for (column, &row) in rows.iter().enumerate() {
        for offset in -3..4 {
            done[((round(row) + offset).clamp(0, last) as usize, start + column)] = 1;
        }
    }
}

/// Follow each rule across the page. `tones` is the ink from 0 to 255.
fn find_rules(tones: &Grid<u8>, straight: usize, shortest: usize, stroke: f64) -> Vec<Rule> {
    let mut thin = tones.map(|v| (v > 127) as u8);
    let mut thick = thin.clone();
    let tall = (1.5 * stroke) as usize + 2;
    erode(&mut thick, tall, 1);
    dilate(&mut thick, tall, 1);
    thin.data.iter_mut().zip(&thick.data).for_each(|(v, thick)| *v &= 1 - thick);
    drop(thick);
    // Letters and other rules interrupt a rule.
    let gap = (3.0 * stroke) as usize | 1;
    dilate(&mut thin, 1, gap);
    erode(&mut thin, 1, gap);
    // One pixel of tolerance on each side, for the bend of a rule within one piece.
    dilate(&mut thin, 3, 1);
    let mut coarse = Grid::new(thin.height, thin.width.div_ceil(SEARCH_STEP));
    for y in 0..thin.height {
        coarse.row_mut(y).iter_mut().zip(thin.row(y).iter().step_by(SEARCH_STEP)).for_each(|(out, v)| *out = *v);
    }
    drop(thin);
    let (labels, stats) = pieces(&straight_stretches(&coarse, straight / SEARCH_STEP), |v| v > 0, true);
    let mut columns = vec![0u64; stats.len()];
    for row in labels.rows() {
        row.iter().enumerate().for_each(|(x, &label)| columns[label as usize] += x as u64);
    }
    let mut order: Vec<usize> = (1..stats.len()).collect();
    order.sort_by_key(|&label| -stats[label][2]);
    let mut seeds = Vec::new();
    for label in order {
        let column = columns[label] as usize / stats[label][4] as usize;
        // The two lines of a double rule can hang together.
        let hit: Vec<u8> = (0..labels.height).map(|y| (labels[(y, column)] == label as i32) as u8).collect();
        seeds.extend(runs_in(&hit).iter().map(|&(start, end)| ((start + end - 1) as f64 / 2.0, column * SEARCH_STEP)));
    }
    drop(labels);
    let (mut done, mut rules) = (Grid::<u8>::new(tones.height, tones.width), Vec::new());
    for &(row, column) in &seeds {
        if done[(row as usize, column)] > 0 {
            continue; // another stretch of a rule that was already followed
        }
        let (after, seen_after) = follow(tones, row, column, stroke, 1);
        let (before, seen_before) = follow(tones, row, column, stroke, -1);
        let start = column + 1 - before.len();
        let rows: Vec<f64> = before.iter().rev().chain(&after[1..]).copied().collect();
        if ((seen_after + seen_before) as f64) < (shortest as f64).max(0.4 * rows.len() as f64) {
            continue;
        }
        mark_rule(&mut done, start, &rows);
        rules.push((start, rows));
    }
    rules
}

/// Mark straight pieces of at least `length` columns that slope up to 10 degrees.
fn straight_stretches(thin: &Grid<u8>, length: usize) -> Grid<u8> {
    // A rule goes on beyond the picture, so half of a stretch is enough at the edge.
    let half = length / 2;
    let mut wide = Grid::filled(thin.height, thin.width + 2 * half, 1u8);
    for y in 0..thin.height {
        wide.row_mut(y)[half..half + thin.width].copy_from_slice(thin.row(y));
    }
    let mut found = Grid::<u8>::new(wide.height, wide.width);
    let step = (-0.18 + 0.015) - -0.18;
    for number in 0..25 {
        let slope = (-0.18 + number as f64 * step) * SEARCH_STEP as f64;
        // First only the starts of long enough pieces stay, then the pieces grow back to their length.
        let starts = joined_along(wide.clone(), slope, length, 1);
        if starts.data.iter().any(|&v| v > 0) {
            let grown = joined_along(starts, slope, length, -1);
            found.data.iter_mut().zip(&grown.data).for_each(|(v, grown)| *v |= grown);
        }
    }
    found.part(0, found.height, half, half + thin.width)
}

/// Join each pixel with the next `length` - 1 ones on a sloping line: forwards all of them must be marked, backwards
/// one is enough. Every round doubles what is joined.
fn joined_along(mut mask: Grid<u8>, slope: f64, length: usize, direction: i64) -> Grid<u8> {
    let mut have = 1;
    while have < length {
        let step = have.min(length - have);
        // Rounded from the start of the line, so that the errors of the rounds do not add up.
        let down = round(slope * (have + step - 1) as f64) - round(slope * (have - 1) as f64);
        join_with_moved(&mut mask, direction * down, direction * step as i64, direction > 0);
        have += step;
    }
    mask
}

/// Join the mask with itself, each pixel with the one `down` rows below and `along` columns further.
fn join_with_moved(mask: &mut Grid<u8>, down: i64, along: i64, both: bool) {
    let (height, width) = (mask.height as i64, mask.width as i64);
    let (first, last) = ((-along).max(0).min(width) as usize, (width - along.max(0)).max(0) as usize);
    let from_first = (first as i64 + along) as usize;
    // Rows are changed in an order in which each is read before it is changed; a copy of one row does the rest.
    let mut other = vec![0u8; mask.width];
    let rows: Box<dyn Iterator<Item = i64>> = if down >= 0 { Box::new(0..height) } else { Box::new((0..height).rev()) };
    for y in rows {
        other.fill(0);
        if (0..height).contains(&(y + down)) && first < last {
            let from = mask.row((y + down) as usize);
            other[first..last].copy_from_slice(&from[from_first..from_first + last - first]);
        }
        let row = mask.row_mut(y as usize).iter_mut().zip(&other);
        if both { row.for_each(|(v, other)| *v &= other) } else { row.for_each(|(v, other)| *v |= other) }
    }
}

/// Follow a rule from its seed to the right (1) or left (-1), straight on where writing covers it. Returns its row in
/// every column until it ends, and the number of columns in which it was seen.
fn follow(tones: &Grid<u8>, mut row: f64, column: usize, stroke: f64, direction: i64) -> (Vec<f64>, usize) {
    let (height, width) = (tones.height as f64, tones.width as i64);
    let reach = stroke as i64 + 1;
    let (mut track, mut missing, mut seen, mut slope, mut usual) = (Vec::new(), 0usize, 0usize, 0f64, f64::NAN);
    for step in 0..tones.width / FOLLOW_STEP + 1 {
        let at = column as i64 + direction * (FOLLOW_STEP * step) as i64;
        if at < 0 || at >= width || row <= reach as f64 || row >= height - reach as f64 - 1.0 {
            break;
        }
        track.push(row as f32 as f64);
        let middle = (row + 0.5) as i64;
        let (mut amount, mut pull) = (0f64, 0f64);
        for offset in -reach..=reach {
            let v = tones[((middle + offset) as usize, at as usize)] as f64 / 255.0;
            amount += v;
            pull += v * offset as f64;
        }
        let there = amount >= 0.3;
        missing = if there { 0 } else { missing + 1 };
        // Only ink that is no thicker than the rule shows where the rule is.
        if there && (usual.is_nan() || amount < 1.4 * usual) {
            let error = pull / amount + middle as f64 - row;
            usual = if usual.is_nan() { amount } else { 0.9 * usual + 0.1 * amount };
            slope = (slope + 0.003 * FOLLOW_STEP as f64 * error).clamp(-0.25, 0.25);
            row += 0.28 * error;
            seen += 1;
        }
        if missing as f64 > 12.0 * stroke / FOLLOW_STEP as f64 {
            break;
        }
        row += FOLLOW_STEP as f64 * slope;
    }
    // A seed at the edge of the page is not followed, and counts as a rule at row 0 that is never seen.
    let kept = (track.len().max(missing) - missing).max(1);
    track.resize(track.len().max(1), 0.0);
    let places: Vec<f64> = (0..kept).map(|i| (i * FOLLOW_STEP) as f64).collect();
    let columns = (0..(kept - 1) * FOLLOW_STEP + 1).map(|x| x as f64);
    (interpolate(columns, &places, &track[..kept]), seen * FOLLOW_STEP)
}

/// Erase a rule, but not the strokes that cross it or stand on it.
fn erase_rule(ink: &mut Grid<f32>, upright: bool, start: usize, rows: &[f64], pen: f64) {
    let (width, height) = (ink.width, if upright { ink.width } else { ink.height } as i64);
    let place = |row: i64, column: usize| if upright { column * width + row as usize } else { row as usize * width + column };
    let reach = (1.5 * pen) as i64 + 2;
    // In each column, only the ink that is connected with the rule: from `top` to `bottom`.
    let mut spans = Vec::with_capacity(rows.len());
    let mut amounts = Vec::with_capacity(rows.len());
    let mut band = vec![0f32; 2 * reach as usize + 1];
    for (k, &row) in rows.iter().enumerate() {
        for (offset, v) in (-reach..=reach).zip(&mut band) {
            let at = round(row) + offset;
            *v = if (0..height).contains(&at) { ink.data[place(at, start + k)] } else { 0.0 };
        }
        let level = |offset: i64| band[(offset + reach) as usize];
        let top = (-reach..=0).rev().find(|&offset| level(offset) < PALE).unwrap_or(-reach - 1);
        let bottom = (0..=reach).find(|&offset| level(offset) < PALE).unwrap_or(reach + 1);
        spans.push((top, bottom));
        amounts.push((top.max(-reach)..=bottom.min(reach)).fold(0f32, |sum, offset| sum + level(offset)));
    }
    let thickness = rule_thickness(&amounts);
    for (k, &row) in rows.iter().enumerate() {
        let ((top, bottom), amount, rule) = (spans[k], amounts[k] as f64, thickness[k]);
        let (top, bottom) = (top as f64, bottom as f64);
        // A stroke that stands on the rule or hangs from it keeps the width of the pen, and loses the rest.
        let edge = rule / 2.0 + 1.5;
        let spare = ((amounts[k] - pen as f32).round_ties_even() as f64).clamp(0.0, rule.ceil());
        let (first, last) = if amount < 1.15 * rule + 0.2 {
            (top, bottom)
        } else if bottom <= edge && top < -edge {
            (bottom - spare, bottom)
        } else if top >= -edge && bottom > edge {
            (top, top + spare)
        } else {
            continue;
        };
        for offset in (-reach..=reach).filter(|&offset| offset as f64 >= first && offset as f64 <= last) {
            let at = round(row) + offset;
            if (0..height).contains(&at) {
                ink.data[place(at, start + k)] = 0.0;
            }
        }
    }
}

/// Ink of the rule alone in each column, from the ink of rule and writing together.
fn rule_thickness(amount: &[f32]) -> Vec<f64> {
    let seen = |part: &[f32]| -> Vec<f64> { part.iter().filter(|&&v| v > 0.3).map(|&v| v as f64).collect() };
    let all = seen(amount);
    if all.is_empty() {
        return vec![0.0; amount.len()];
    }
    // Measured in short parts, because a photo is sharper in some places. Some columns of each part hold nothing but
    // the rule, even under a full line of writing, and these have the least ink.
    let count = (amount.len() / 200).max(1);
    let whole = percentile(&all, 15.0);
    let (mut middles, mut local, mut start) = (Vec::new(), Vec::new(), 0);
    for number in 0..count {
        let end = start + amount.len() / count + (number < amount.len() % count) as usize;
        let some = seen(&amount[start..end]);
        let least = if some.is_empty() { whole } else { percentile(&some, 15.0).min(1.5 * whole) };
        let thin: Vec<f64> = some.into_iter().filter(|&v| v < 1.35 * least).collect();
        local.push(if thin.is_empty() { least } else { median(&thin) });
        middles.push((start + end - 1) as f64 / 2.0);
        start = end;
    }
    interpolate((0..amount.len()).map(|x| x as f64), &middles, &local)
}

// ---------- dirt ----------
/// Scribbled-out words: strokes packed so densely that they form a blob no letter has.
fn erase_crossed_out(ink: &mut Grid<f32>, stroke: f64) {
    let size = |size: f64| size as usize | 1;
    let solid = ink.map(|v| (v > SOLID) as u8);
    let closing = size((1.2 * stroke).max(3.0));
    let filled = erode_disc(&dilate_disc(&solid, closing), closing);
    let opening = size(4.5 * stroke);
    let blobs = erode_disc(&filled, opening);
    if blobs.data.iter().all(|&v| v == 0) {
        return;
    }
    let blobs = dilate_disc(&blobs, opening);
    let (labels, stats) = pieces(&solid, |v| v > 0, true);
    let mut inside = vec![0usize; stats.len()];
    labels.data.iter().zip(&blobs.data).filter(|(_, blob)| **blob > 0).for_each(|(&label, _)| inside[label as usize] += 1);
    // Tight loops make small blobs in good words, so the blob must be a large part of the piece.
    let scribbled: Vec<bool> = (0..stats.len()).map(|label| label > 0 && inside[label] as f64 > 0.45 * stats[label][4] as f64).collect();
    erase(ink, &labels, &scribbled);
}

/// Dirt smaller than any dot, and paper folds: long lines much thinner than the pen.
fn erase_specks_and_folds(ink: &mut Grid<f32>, stroke: f64) {
    let (labels, stats) = pieces(ink, |v| v > SOLID, true);
    let unwanted: Vec<bool> = stats.iter().enumerate().map(|(label, &[_, _, wide, high, area])| {
        let speck = (area as f64) < (0.25 * stroke * stroke).max(4.0);
        label > 0 && (speck || (wide as f64) < 0.6 * stroke && high as f64 > 6.0 * stroke)
    }).collect();
    erase(ink, &labels, &unwanted);
}

/// Turn the page so that the text rows are level.
fn straighten(ink: Grid<f32>) -> Grid<f32> {
    let scale = 400.0 / ink.width as f64;
    let small = resized(&ink, round(ink.height as f64 * scale) as usize, 400, (1.0 / scale, 1.0 / scale));
    let (mut best, mut most) = (0.0, f32::NEG_INFINITY);
    for number in 0..41 {
        let angle = -10.0 + 0.5 * number as f64;
        let profile: Vec<f32> = turn(&small, angle).rows().map(sum).collect();
        let steps: Vec<f32> = profile.windows(2).map(|pair| pair[1] - pair[0]).collect();
        let mean = sum(&steps) / steps.len() as f32;
        let spread = sum(&steps.iter().map(|v| (v - mean) * (v - mean)).collect::<Vec<_>>()) / steps.len() as f32;
        if spread > most {
            (best, most) = (angle, spread);
        }
    }
    if best.abs() > 0.2 { turn(&ink, best) } else { ink }
}

fn turn(ink: &Grid<f32>, angle: f64) -> Grid<f32> {
    let (x, y) = (ink.width as f64 / 2.0, ink.height as f64 / 2.0);
    let (sine, cosine) = (angle * std::f64::consts::PI / 180.0).sin_cos();
    let matrix = [cosine, sine, (1.0 - cosine) * x - sine * y, -sine, cosine, sine * x + (1.0 - cosine) * y];
    warp(ink, matrix, ink.height, ink.width)
}

/// The page turned to the left by quarter turns, for photos that were taken sideways.
pub fn turned(ink: &Grid<f32>, quarter_turns: usize) -> Grid<f32> {
    if quarter_turns == 0 {
        return ink.clone();
    }
    let mut turned = if quarter_turns == 2 { ink.clone() } else { ink.turned_over() };
    let width = turned.width;
    match quarter_turns {
        1 => turned = upside_down(turned),
        2 => turned.data.reverse(),
        _ => turned.data.chunks_exact_mut(width).for_each(<[f32]>::reverse),
    }
    straighten(turned)
}

fn upside_down(mut picture: Grid<f32>) -> Grid<f32> {
    let (height, width) = (picture.height, picture.width);
    let (above, below) = picture.data.split_at_mut(height / 2 * width);
    above.chunks_exact_mut(width).zip(below.chunks_exact_mut(width).rev()).for_each(|(a, b)| a.swap_with_slice(b));
    picture
}

// ---------- lines ----------
fn ink_per_row(ink: &Grid<f32>) -> (Vec<f64>, usize, usize) {
    let profile: Vec<f32> = ink.rows().map(sum).collect();
    let least = 0.02 * profile.iter().copied().fold(0.0, f32::max);
    let top = profile.iter().position(|&v| v > least).unwrap_or(0);
    let bottom = profile.iter().rposition(|&v| v > least).unwrap_or(0);
    (profile.into_iter().map(f64::from).collect(), top, bottom)
}

/// Possible numbers of lines, the likeliest first, from the repeat distances of the row profile.
pub fn guess_line_counts(ink: &Grid<f32>) -> Vec<usize> {
    let (profile, top, bottom) = ink_per_row(ink);
    let profile = &profile[top..=bottom];
    let count = profile.len();
    let (fine, coarse) = (smooth(profile, 2.0), smooth(profile, count as f64 / 6.0));
    let centred: Vec<f64> = fine.iter().zip(&coarse).map(|(a, b)| a - b).collect();
    let alike: Vec<f64> = (0..count).map(|shift| centred[shift..].iter().zip(&centred).map(|(a, b)| a * b).sum()).collect();
    let (low, high) = ((count / 30).max(12), (count / 2).max(14).min(count));
    let mut peaks: Vec<usize> = (low..high.max(low)).filter(|&i| {
        alike[i.saturating_sub(5)..(i + 6).min(count)].iter().all(|&v| v <= alike[i])
    }).collect();
    // Not corrected for length: that favours one line distance over its multiples.
    peaks.sort_by(|&a, &b| alike[b].total_cmp(&alike[a]));
    let mut counts = Vec::new();
    for peak in peaks {
        let guess = round(count as f64 / peak as f64).max(1) as usize;
        if !counts.contains(&guess) {
            counts.push(guess);
        }
    }
    if counts.is_empty() { vec![1] } else { counts }
}

/// Rows of the text lines: as much ink as possible, evenly spaced (dynamic programming).
pub fn line_centres(ink: &Grid<f32>, count: usize) -> Vec<usize> {
    let (profile, top, bottom) = ink_per_row(ink);
    let pitch = (bottom - top) as f64 / count as f64;
    if count == 1 || pitch < 8.0 {
        return vec![(top + bottom) / 2];
    }
    let mut dense = smooth(&profile, pitch / 7.0);
    let most = dense.iter().copied().fold(f64::MIN, f64::max);
    dense.iter_mut().for_each(|v| *v /= most);
    let rows = profile.len();
    let mut score = vec![f64::NEG_INFINITY; rows];
    let end = rows.min((top as f64 + 1.3 * pitch) as usize);
    score[top..end].copy_from_slice(&dense[top..end]);
    let offsets = (0.55 * pitch) as usize..(1.7 * pitch) as usize;
    let unevenness: Vec<f64> = offsets.clone().map(|offset| ((offset as f64 - pitch) / pitch).powi(2)).collect();
    let mut back = Vec::new();
    for _ in 1..count {
        let mut next = vec![f64::NEG_INFINITY; rows];
        let mut from = vec![0usize; rows];
        for row in top + offsets.start..=bottom {
            let (mut best, mut chosen) = (f64::NEG_INFINITY, offsets.start);
            for (offset, cost) in offsets.clone().zip(&unevenness).take_while(|(offset, _)| *offset <= row) {
                if score[row - offset] - cost > best {
                    (best, chosen) = (score[row - offset] - cost, offset);
                }
            }
            next[row] = best + dense[row];
            from[row] = row.saturating_sub(chosen);
        }
        score = next;
        back.push(from);
    }
    let last = (0..rows).rev().max_by(|&a, &b| score[a].total_cmp(&score[b])).unwrap_or(0);
    let mut centres = vec![last];
    back.iter().rev().for_each(|from| centres.push(from[centres[centres.len() - 1]]));
    centres.reverse();
    centres
}

/// One cropped ink picture per written line, top to bottom. `centres` are the rows of the lines.
pub fn split_lines(ink: &Grid<f32>, centres: &[usize]) -> Vec<Sparse<f32>> {
    let count = centres.len();
    if count == 1 {
        return vec![Sparse::pack(&crop(ink))];
    }
    let seams = seams_between(ink, centres);
    // Calls `each` with the place of every pixel that has ink, and the line whose seams it lies between.
    let with_line = |each: &mut dyn FnMut(usize, usize)| {
        let mut line = vec![0usize; ink.width];
        for y in 0..ink.height {
            for x in 0..ink.width {
                while line[x] + 1 < count && y > seams[(line[x], x)] {
                    line[x] += 1;
                }
                if ink.data[y * ink.width + x] != 0.0 {
                    each(y * ink.width + x, line[x]);
                }
            }
        }
    };
    // A whole stroke belongs to one line, even when its tail crosses the seam.
    let (mut labels, stats) = pieces(ink, |v| v > PALE, true);
    let mut votes = vec![0f64; stats.len() * count];
    with_line(&mut |at, line| votes[labels.data[at] as usize * count + line] += ink.data[at] as f64);
    let home: Vec<Option<usize>> = votes.chunks_exact(count).enumerate().map(|(stroke, votes)| {
        let total: f64 = votes.iter().sum();
        let line = (0..count).rev().max_by(|&a, &b| votes[a].total_cmp(&votes[b]))?;
        (stroke > 0 && votes[line] / total.max(1e-6) > 0.75).then_some(line)
    }).collect();
    let mut boxes = vec![[usize::MAX, 0, usize::MAX, 0]; count];
    with_line(&mut |at, line| {
        let line = home[labels.data[at] as usize].unwrap_or(line);
        labels.data[at] = line as i32;
        if ink.data[at] > PALE {
            let (y, x, own) = (at / ink.width, at % ink.width, &mut boxes[line]);
            *own = [own[0].min(y), own[1].max(y), own[2].min(x), own[3].max(x)];
        }
    });
    boxes.iter().enumerate().filter(|(_, own)| own[0] <= own[1]).filter_map(|(line, &[top, bottom, left, right])| {
        let (top, left) = (top.saturating_sub(MARGIN), left.saturating_sub(MARGIN));
        let mut picture = Grid::new(bottom + MARGIN + 1 - top, right + MARGIN + 1 - left);
        for y in top..(top + picture.height).min(ink.height) {
            for x in left..(left + picture.width).min(ink.width) {
                let at = y * ink.width + x;
                if ink.data[at] != 0.0 && labels.data[at] == line as i32 {
                    picture[(y - top, x - left)] = ink.data[at];
                }
            }
        }
        (picture.height.min(picture.width) >= 10).then(|| Sparse::pack(&picture))
    }).collect()
}

/// The part of a picture that has ink, with a little paper around it.
pub fn crop(ink: &Grid<f32>) -> Grid<f32> {
    let Some([top, bottom, left, right]) = ink.bounds(|v| v > PALE) else { return ink.part(0, 1, 0, 1) };
    ink.part(top.saturating_sub(MARGIN), (bottom + MARGIN).min(ink.height), left.saturating_sub(MARGIN), (right + MARGIN).min(ink.width))
}

/// Between each two lines, the path from the left edge to the right that crosses as little ink as possible.
fn seams_between(ink: &Grid<f32>, centres: &[usize]) -> Grid<usize> {
    let mut seams = Grid::new(centres.len() - 1, ink.width);
    // Two columns are taken together, and the one with more ink counts.
    let width = ink.width / 2;
    for (k, pair) in centres.windows(2).enumerate() {
        let (top, height) = (pair[0], pair[1] - pair[0]);
        let off_middle: Vec<f64> = (0..height).map(|y| {
            let from_middle = (y as f64 - height as f64 / 2.0).abs() / height as f64;
            0.03 + 0.15 * (from_middle * from_middle)
        }).collect();
        let cost = |x: usize, y: usize| {
            let at = (top + y) * ink.width + 2 * x;
            ((ink.data[at].max(ink.data[at + 1]) * 3.0) as f64 + off_middle[y]) as f32
        };
        // One number more on each side, so that the path cannot leave its strip.
        let mut total = vec![f32::INFINITY; height + 2];
        (0..height).for_each(|y| total[y + 1] = cost(0, y));
        let mut back = Grid::<i8>::new(width, height);
        let mut next = total.clone();
        for x in 1..width {
            for (y, back) in back.row_mut(x).iter_mut().enumerate() {
                let (up, same, down) = (total[y] + 0.02, total[y + 1], total[y + 2] + 0.02);
                let best = up.min(same).min(down);
                *back = if up == best { -1 } else if same == best { 0 } else { 1 };
                next[y + 1] = cost(x, y) + best;
            }
            std::mem::swap(&mut total, &mut next);
        }
        let mut row = (0..height).rev().max_by(|&a, &b| total[b + 1].total_cmp(&total[a + 1])).unwrap_or(0);
        for x in (0..width).rev() {
            seams[(k, 2 * x)] = top + row;
            seams[(k, 2 * x + 1)] = top + row;
            if x > 0 {
                row = (row as i64 + back[(x, row)] as i64).clamp(0, height as i64 - 1) as usize;
            }
        }
        if ink.width % 2 == 1 && width > 0 {
            seams[(k, ink.width - 1)] = seams[(k, ink.width - 2)];
        }
    }
    seams
}
