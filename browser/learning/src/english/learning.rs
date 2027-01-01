//! Learn an English hand from written pages: murmurink/handwriting/english/learning.py once more. The limits were measured there, and
//! its comments say how.
use super::cutting::{CutWord, cut_line, is_dotted};
use super::drawing::draw_word;
use super::pages::WrittenPage;
use super::samples::{Hand, LONGEST, mirrored, take_sample};
use super::words::likelihood;
use crate::drawing::{Drawing, Placed, paste};
use crate::font::BaseFont;
use crate::grid::{Grid, Sparse};
use crate::numbers::{Random, fitted_polynomial, interpolate, median, round, sum};
use crate::reader::{Reader, best_path, certainties, highest};
use crate::samples::{Gaps, Repair, Sample, side_gap};
use crate::threads::leave_if_stopped;
use crate::vision::{blur, warp};
use std::collections::{HashMap, HashSet};

// Letters that stand on the writing line, and those of them that are as high as an x.
const SITTING: &str = "abcdehiklmnorstuvwxzABCDEFGHIKLMNOPRSTUVWXYZ0123456789";
const SMALL: &str = "acemnorsuvwxz";
const DEEP: &str = "gjpqy";
const OUTGROWN: f64 = 0.6; // heights of an x by which a letter may be higher, deeper or wider than usual
const OFF_THE_LINE: f64 = 0.3; // the same for a letter that should stand on the writing line, but hangs or floats
const SHRUNK: f64 = 0.5; // of the usual width; a neighbour has a part of a letter that is narrower
const DOTS_USUAL: f64 = 0.25; // share of the letters i and j with a dot from which one without it is a slip of the pen
const NO_DOT: f64 = 1.5; // cost of such a slip
const LOST: f64 = -2.5; // a letter read with less certainty than this is missing or wrong
const MAX_SAMPLES: usize = 6; // of the same letters
const MAX_COST: f64 = 2.2; // above this a sample looks too different from the others of its letters
const UNTESTED_COST: f64 = 0.8;
const BADLY_READ: f64 = 1.0; // a sample whose tests are this unsure on average is not used at all
const SAMPLES_PER_LINE: usize = 12;
const ROOM_ALONE: f64 = 1.5; // paper between samples that are read alone, in heights of an x
const ALONE_COST: f64 = 0.15;
const WORST_ALONE: f64 = 12.0;
const MISREAD_ALONE: f64 = 3.0; // loss per letter; single letters are kept, because many are hard to tell without a word
const PRACTICE_LINES: usize = 40;
const PRACTICE_WORDS: usize = 10;
const WORDS_PER_LINE: usize = 6;
const REPAIR_TRIES: usize = 4;
const COMMON_WORDS: &str = include_str!("../../../../murmurink/handwriting/english/common_words.txt");

/// A page whose words are cut into letters.
pub struct Measured {
    lines: Vec<MeasuredLine>,
    stroke: f64,
    darkness: f64,
    line_height: f64,
    slant: f64,
}

struct MeasuredLine {
    ink: Sparse<f32>,
    words: Vec<CutWord>,
    level: Vec<f64>, // row of the writing line in every column
    sway: f64,
    letter_gaps: Vec<f64>,
    word_gaps: Vec<f64>,
}

// ---------- from lines to samples ----------
/// Cut all words of a page.
pub fn measure(page: WrittenPage) -> Measured {
    let WrittenPage { lines, stroke, darkness, line_height, slant } = page;
    let lines = lines.into_iter().map(|line| {
        leave_if_stopped();
        let packed = line.ink.clone();
        let (ink, words) = cut_line(line, stroke);
        let (level, sway) = writing_line(ink.height, ink.width, &words);
        let (letter_gaps, word_gaps) = measure_gaps(&words, stroke);
        MeasuredLine { ink: packed, words, level, sway, letter_gaps, word_gaps }
    }).collect();
    Measured { lines, stroke, darkness, line_height, slant }
}

/// Collect samples of letters and of runs of letters, with a first guess of how good each one is.
pub fn make_hand(pages: Vec<Measured>) -> Hand {
    let usual = |value: fn(&Measured) -> f64| median(&pages.iter().map(value).collect::<Vec<_>>());
    let stroke = usual(|page| page.stroke);
    let (darkness, line_height, slant) = (usual(|page| page.darkness), usual(|page| page.line_height), usual(|page| page.slant));
    let lines: Vec<MeasuredLine> = pages.into_iter().flat_map(|page| page.lines).collect();
    let words: Vec<(&CutWord, &[f64])> = lines.iter().flat_map(|line| line.words.iter().map(|word| (word, &line.level[..]))).collect();
    let letters = || words.iter().flat_map(|(word, _)| (0..word.places.len()).map(move |k| (*word, k, &word.places[k])));
    let heights: Vec<f64> = letters().filter(|(_, _, place)| SMALL.contains(place.letter) && place.certainty > LOST)
        .filter_map(|(word, k, _)| word.boxes[k].map(|[top, bottom, ..]| (bottom - top) as f64)).collect();
    let x_height = if heights.is_empty() { 6.0 * stroke } else { median(&heights) };
    let mut foreign = find_outgrown(&words, x_height);
    foreign.extend(beside_nothing(&words));
    let dotted: Vec<bool> = letters().filter(|(_, _, place)| is_dotted(place.letter) && place.certainty > LOST).map(|(word, k, _)| word.has_dot[k]).collect();
    let dots = dotted.iter().filter(|&&has_dot| has_dot).count() as f64;
    let no_dot = if !dotted.is_empty() && dots / dotted.len() as f64 >= DOTS_USUAL { NO_DOT } else { 0.0 };
    let joints: Vec<bool> = words.iter().flat_map(|(word, _)| word.joints.iter().map(Option::is_some)).collect();
    let gaps = |of: fn(&MeasuredLine) -> &Vec<f64>| lines.iter().flat_map(of).copied().collect::<Vec<f64>>();
    let sways: Vec<f64> = lines.iter().map(|line| line.sway).collect();
    let mut hand = Hand {
        stroke, line_height, darkness, slant, x_height,
        letter_gaps: Gaps::new(gaps(|line| &line.letter_gaps), stroke), word_gaps: gaps(|line| &line.word_gaps),
        joined: joints.iter().filter(|&&joined| joined).count() as f64 / joints.len().max(1) as f64,
        sway: median(&sways).min(stroke / 2.0),
        samples: Vec::new(), options: Vec::new(), places: HashMap::new(), from_font: HashMap::new(), repairs: Vec::new(),
    };
    let mut found = Found::default();
    let mut number = 0;
    for line in &lines {
        leave_if_stopped();
        let ink = line.ink.unpack();
        for word in &line.words {
            if word.sure {
                found.collect(&ink, word, &line.level, |k| foreign.contains(&(number, k as i64)), no_dot);
            }
            number += 1;
        }
    }
    for (letters, some) in found.samples {
        let kept = best_of(some, &letters, x_height);
        if !kept.is_empty() {
            let first = hand.samples.len();
            hand.samples.extend(kept);
            hand.options.push((letters, (first..hand.samples.len()).collect()));
        }
    }
    hand.number();
    hand
}

/// Row of the writing line in every column, from the letters that stand on it, and how much it sways.
fn writing_line(height: usize, width: usize, words: &[CutWord]) -> (Vec<f64>, f64) {
    let mut standing: Vec<(f64, f64)> = Vec::new();
    for word in words {
        for (place, own) in word.places.iter().zip(&word.boxes) {
            if let Some([_, bottom, ..]) = own.filter(|_| SITTING.contains(place.letter) && place.certainty > LOST) {
                standing.push((place.centre, bottom as f64));
            }
        }
    }
    if standing.len() < 4 {
        let bottoms: Vec<f64> = standing.iter().map(|(_, bottom)| *bottom).collect();
        let row = if bottoms.is_empty() { height as f64 * 0.7 } else { median(&bottoms) };
        return (vec![row; width], 0.0);
    }
    standing.sort_by(|a, b| a.0.total_cmp(&b.0));
    let (mut slope, mut start) = (0.0, 0.0);
    let mut good = vec![true; standing.len()];
    for _ in 0..3 { // a letter that was cut wrongly must not pull the line
        let (places, bottoms): (Vec<f64>, Vec<f64>) = standing.iter().zip(&good).filter(|(_, good)| **good).map(|(one, _)| *one).unzip();
        (slope, start) = if places.len() > 8 {
            let factors = fitted_polynomial(&places, &bottoms, 1);
            (factors[0], factors[1])
        } else { (0.0, median(&bottoms)) };
        let off: Vec<f64> = standing.iter().map(|(place, bottom)| (bottom - (slope * place + start)).abs()).collect();
        let limit = (2.0 * median(&off)).max(2.0);
        good = off.iter().map(|&off| off < limit).collect();
    }
    let (places, rest): (Vec<f64>, Vec<f64>) = standing.iter().map(|(place, bottom)| (*place, bottom - (slope * place + start))).unzip();
    // Writing lines sway a little.
    let local: Vec<f64> = (0..rest.len()).map(|i| median(&rest[i.saturating_sub(3)..(i + 4).min(rest.len())])).collect();
    let moves = interpolate((0..width).map(|x| x as f64), &places, &local);
    let level = moves.into_iter().enumerate().map(|(x, by)| slope * x as f64 + start + by).collect();
    let middle = local.iter().sum::<f64>() / local.len() as f64;
    (level, (local.iter().map(|v| (v - middle).powi(2)).sum::<f64>() / local.len() as f64).sqrt())
}

/// Room between letters that are not connected, and between words.
fn measure_gaps(words: &[CutWord], stroke: f64) -> (Vec<f64>, Vec<f64>) {
    // Measured in the mirror, as it is used: there the first of two shapes is on the right, and columns count from the other side.
    let room = |last: &[Option<i64>], first: &[Option<i64>]| -> Option<f64> {
        let turned = |edge: &[Option<i64>]| edge.iter().map(|column| column.map(|x| -x)).collect::<Vec<_>>();
        side_gap(&turned(last), &turned(first), stroke).map(|room| room as f64)
    };
    let (mut inside, mut between) = (Vec::new(), Vec::new());
    let owners: Vec<Grid<u8>> = words.iter().map(|word| word.owner.unpack()).collect();
    for (word, owner) in words.iter().zip(&owners) {
        for k in (0..word.joints.len()).filter(|&k| word.joints[k].is_none()) {
            let last: Vec<_> = owner.rows().map(|row| row.iter().rposition(|&v| v as usize == k + 1).map(|x| x as i64)).collect();
            let first: Vec<_> = owner.rows().map(|row| row.iter().position(|&v| v as usize == k + 2).map(|x| x as i64)).collect();
            inside.extend(room(&last, &first));
        }
    }
    for (pair, own) in words.windows(2).zip(owners.windows(2)) {
        // Of the first word only what does not reach beyond the second one.
        let end = (pair[1].left + own[1].width).saturating_sub(pair[0].left).min(own[0].width);
        let last: Vec<_> = own[0].rows().map(|row| row[..end].iter().rposition(|&v| v > 0).map(|x| (x + pair[0].left) as i64)).collect();
        let first: Vec<_> = own[1].rows().map(|row| row.iter().position(|&v| v > 0).map(|x| (x + pair[1].left) as i64)).collect();
        between.extend(room(&last, &first).filter(|&room| room > 0.0));
    }
    (inside, between)
}

/// How far a letter reaches above and below the writing line, and its width.
type Reach = [f64; 3];

fn usual_reach(some: &[Reach]) -> Reach {
    std::array::from_fn(|i| median(&some.iter().map(|reach| reach[i]).collect::<Vec<_>>()))
}

/// Letters with ink of a neighbour or of another line, as (number of the word, index): they are much larger than usual, or the
/// neighbour is much narrower.
fn find_outgrown(words: &[(&CutWord, &[f64])], x_height: f64) -> HashSet<(usize, i64)> {
    #[derive(Clone, Copy, PartialEq, Eq, Hash)]
    enum Shape { Small, Deep, Tall }
    let mut kinds: HashMap<Shape, Vec<Reach>> = HashMap::new();
    // A dot is there or not, so letters with one are compared with all tall letters.
    let mut reaches: HashMap<(Option<char>, Shape), Vec<(usize, i64, Reach)>> = HashMap::new();
    for (number, (word, level)) in words.iter().enumerate() {
        for (k, (place, own)) in word.places.iter().zip(&word.boxes).enumerate() {
            let Some([top, bottom, left, right]) = own.filter(|_| place.letter.is_alphanumeric()) else { continue };
            let here = level[place.centre.clamp(0.0, (level.len() - 1) as f64) as usize];
            let reach = [here - top as f64, bottom as f64 - here, (right - 1 - left) as f64];
            let shape = if SMALL.contains(place.letter) { Shape::Small } else if DEEP.contains(place.letter) { Shape::Deep } else { Shape::Tall };
            kinds.entry(shape).or_default().push(reach);
            let letter = (!is_dotted(place.letter)).then_some(place.letter);
            reaches.entry((letter, shape)).or_default().push((number, k as i64, reach));
        }
    }
    let mut outgrown = HashSet::new();
    for ((letter, shape), some) in &reaches {
        let is_known = some.len() > 2 && letter.is_some();
        let usual = if is_known { usual_reach(&some.iter().map(|(.., reach)| *reach).collect::<Vec<_>>()) } else { usual_reach(&kinds[shape]) };
        let sits = *shape == Shape::Small || letter.is_some_and(|letter| SITTING.contains(letter));
        for &(word, k, reach) in some {
            let [up, down, wide]: Reach = std::array::from_fn(|i| (reach[i] - usual[i]) / x_height);
            if up.max(down) > OUTGROWN || sits && down.abs() > OFF_THE_LINE || is_known && wide > OUTGROWN {
                outgrown.insert((word, k));
            } else if is_known && reach[2] < SHRUNK * usual[2] {
                outgrown.extend([(word, k - 1), (word, k), (word, k + 1)]);
            }
        }
    }
    outgrown
}

/// Letters beside one that got no ink, as in `find_outgrown`. A comma that touches the last letter went to it.
fn beside_nothing(words: &[(&CutWord, &[f64])]) -> Vec<(usize, i64)> {
    words.iter().enumerate().flat_map(|(number, (word, _))| {
        let empty = word.boxes.iter().enumerate().filter(|(_, own)| own.is_none());
        empty.flat_map(move |(k, _)| [(number, k as i64 - 1), (number, k as i64 + 1)])
    }).collect()
}

/// The samples of the same letters, in the order in which they come.
#[derive(Default)]
struct Found {
    samples: Vec<(Vec<char>, Vec<Sample>)>,
    places: HashMap<Vec<char>, usize>,
}

impl Found {
    /// Take a sample of every run of letters in the word, without foreign ones. `no_dot` is the cost of an i or j without its dot.
    fn collect(&mut self, ink: &Grid<f32>, word: &CutWord, level: &[f64], is_foreign: impl Fn(usize) -> bool, no_dot: f64) {
        let owner = word.owner.unpack();
        let many = word.places.len();
        let slips: Vec<f64> = word.places.iter().zip(&word.has_dot).map(|(place, &has_dot)| {
            if is_dotted(place.letter) && !has_dot { no_dot } else { 0.0 }
        }).collect();
        for first in 0..many {
            for last in first..many.min(first + LONGEST) {
                if is_foreign(last) {
                    break; // neither this run nor a longer one
                }
                if first > 0 && !word.clean[first - 1] || last + 1 < many && !word.clean[last] {
                    continue; // the cut goes through a letter
                }
                // One wrong letter spoils the whole run, so the worst letter counts.
                let doubt = word.places[first..=last].iter().map(|place| -place.certainty).fold(f64::MIN, f64::max);
                if doubt >= -LOST {
                    continue;
                }
                let Some(mut sample) = take_sample(ink, word, &owner, level, first, last) else { continue };
                sample.cost = 0.4 * doubt + slips[first..=last].iter().sum::<f64>();
                let letters = &word.text[first..=last];
                let place = *self.places.entry(letters.to_vec()).or_insert_with(|| {
                    self.samples.push((letters.to_vec(), Vec::new()));
                    self.samples.len() - 1
                });
                self.samples[place].1.push(sample);
            }
        }
    }
}

/// The most usual samples. One that looks different from the others was probably cut or named wrongly.
fn best_of(mut some: Vec<Sample>, letters: &[char], x_height: f64) -> Vec<Sample> {
    if letters.len() == 1 && SMALL.contains(letters[0]) {
        some.retain(|s| {
            let height = s.ink.height as f64 - 5.0;
            0.45 * x_height < height && height < 1.9 * x_height
        });
    }
    if some.is_empty() {
        return some;
    }
    let usual = usual_reach(&some.iter().map(|s| [s.ink.height as f64, s.ink.width as f64, s.base]).collect::<Vec<_>>());
    let unlike = unlikeness(&some, x_height);
    for (sample, unlike) in some.iter_mut().zip(unlike) {
        let (high, wide) = (sample.ink.height as f64, sample.ink.width as f64);
        sample.cost += (wide / usual[1]).ln().abs() + 1.5 * (high / usual[0]).ln().abs() + (sample.base - usual[2]).abs() / x_height + 2.0 * unlike as f64;
    }
    some.retain(|sample| sample.cost < MAX_COST);
    some.sort_by(|a, b| a.cost.total_cmp(&b.cost));
    some.truncate(MAX_SAMPLES);
    some
}

/// How different each sample looks from the others of the same letters: 0 is equal, 1 has nothing in common.
///
/// A letter that lost a part to its neighbour, or brought a part of it along, stands out here.
fn unlikeness(some: &[Sample], x_height: f64) -> Vec<f32> {
    if some.len() < 3 {
        return vec![0.4; some.len()]; // nothing to compare with, so no better than a middling one
    }
    let scale = 12.0 / x_height;
    let pictures: Vec<Vec<f32>> = some.iter().map(|sample| {
        let columns = 24 + 14 * sample.letters.len();
        // The writing line and the middle of the letters are at the same place in all pictures.
        let across = columns as f64 / 2.0 - scale * sample.ink.width as f64 / 2.0;
        let matrix = [scale, 0.0, across, 0.0, scale, 32.0 - scale * sample.base].map(|v| v as f32 as f64);
        let mut small = blur(&warp(&sample.ink.map(|v| v as f32 / 255.0), matrix, 48, columns), 1.2, 1.2).data;
        let length = product(&small, &small).sqrt().max(1e-6);
        small.iter_mut().for_each(|v| *v /= length);
        small
    }).collect();
    let nearest = (some.len() / 2).max(1); // many hands have two shapes of a letter, so half of the others is enough
    (0..some.len()).map(|i| {
        let mut alike: Vec<f32> = (0..some.len()).map(|k| if k == i { 0.0 } else { product(&pictures[i], &pictures[k]) }).collect();
        alike.sort_by(f32::total_cmp);
        1.0 - sum(&alike[some.len() - nearest..]) / nearest as f32
    }).collect()
}

fn product(a: &[f32], b: &[f32]) -> f32 {
    a.iter().zip(b).map(|(a, b)| *a as f64 * *b as f64).sum::<f64>() as f32
}

// ---------- checking with the reader ----------
/// Put mirrored shapes beside each other so that they read from left to right, with room after each, and turn them round.
fn as_line<'a>(shapes: impl DoubleEndedIterator<Item = (&'a Grid<f32>, f64)>, room: usize) -> Grid<f32> {
    let (mut placed, mut x) = (Vec::new(), 0);
    for (ink, base) in shapes.rev() { // mirrored, so the line starts on the right
        placed.push(Placed { ink: ink.clone(), x, base });
        x += (ink.width + room) as i64;
    }
    mirrored(paste(&placed).0)
}

/// Read every sample without neighbours, and charge or drop those that look like something else.
///
/// This finds letters that took a stroke of their neighbour along or lost one to it. In a word the reader is more forgiving,
/// because it expects words.
pub fn read_alone(hand: &mut Hand, reader: &Reader, progress: &mut dyn FnMut(f64)) {
    let samples: Vec<usize> = hand.options.iter().flat_map(|(_, some)| some.iter().copied()).collect();
    let room = round(ROOM_ALONE * hand.x_height) as usize;
    let mut misread = HashSet::new();
    let lines = samples.chunks(SAMPLES_PER_LINE);
    let count = lines.len();
    for (number, line) in lines.enumerate() {
        progress(number as f64 / count as f64);
        let inks: Vec<Grid<f32>> = line.iter().map(|&s| hand.samples[s].ink.map(|v| v as f32 / 255.0)).collect();
        let shapes = inks.iter().zip(line).map(|(ink, &s)| (ink, hand.samples[s].base));
        let ink = as_line(shapes.collect::<Vec<_>>().into_iter(), room).padded(0, 0, room / 2, room - room / 2);
        let (scores, step) = reader.scores(&ink);
        let mut x = 0;
        for (&number, ink) in line.iter().zip(&inks) {
            let row = |x: usize| (round(x as f64 / step) as usize).min(scores.height);
            let own: Vec<&[f32]> = (row(x)..row(x + ink.width + room)).map(|y| scores.row(y)).collect();
            x += ink.width + room;
            let sample = &mut hand.samples[number];
            let letters = reader.characters(sample.letters.iter().map(|letter| letter.first));
            // How much more likely the reader finds what it sees than these letters.
            let seen = sum(&own.iter().map(|row| row[highest(row)]).collect::<Vec<_>>()) as f64;
            let loss = (seen - likelihood(&own, &letters)).max(0.0);
            sample.cost += ALONE_COST * loss.min(WORST_ALONE);
            if letters.len() > 1 && loss > MISREAD_ALONE * letters.len() as f64 {
                misread.insert(number);
            }
        }
    }
    hand.leave_out(&misread);
}

/// Write words, read them back, charge the samples that are hard to read, and drop those that are misread.
pub fn practise(hand: &mut Hand, reader: &Reader, font: &BaseFont, progress: &mut dyn FnMut(f64)) {
    let mut chance = Random::new(1);
    let common: Vec<Vec<char>> = crate::letters::words(COMMON_WORDS);
    for number in 0..PRACTICE_LINES {
        progress(number as f64 / PRACTICE_LINES as f64);
        // Letters seldom used in common words would otherwise stay untested.
        let untested: Vec<char> = hand.options.iter()
            .filter(|(letters, some)| letters.len() == 1 && some.iter().any(|&s| hand.samples[s].tests.len() < 2)).map(|(letters, _)| letters[0]).collect();
        let aimed = chance.sample(untested.len(), untested.len().min(PRACTICE_WORDS / 3));
        let mut words: Vec<Vec<char>> = aimed.into_iter().map(|i| word_with(untested[i], &common, &mut chance)).collect();
        let missing = PRACTICE_WORDS - words.len();
        words.extend(chance.sample(common.len(), missing).into_iter().map(|i| common[i].clone()));
        let drawings: Vec<Drawing> = words.iter().map(|word| draw_word(hand, font, word, number, &Repair::default(), true)).collect();
        for (drawing, certainty) in drawings.iter().zip(read_back(hand, reader, &words, &drawings)) {
            for (&sample, sure) in drawing.samples.iter().zip(certainty) {
                hand.samples[sample].tests.push(sure.max(-6.0));
            }
        }
    }
    let mut unwanted = HashSet::new();
    for (_, some) in &hand.options {
        let mean = |sample: &Sample| sample.tests.iter().sum::<f64>() / sample.tests.len() as f64;
        for &s in some {
            let sample = &mut hand.samples[s];
            sample.cost += if sample.tests.is_empty() { UNTESTED_COST } else { 0.7 * -mean(sample) };
        }
        let limit = some.iter().map(|&s| hand.samples[s].cost).fold(f64::MAX, f64::min) + 1.5; // one that costs much more is never chosen
        unwanted.extend(some.iter().filter(|&&s| {
            let sample = &hand.samples[s];
            sample.cost > limit || !sample.tests.is_empty() && mean(sample) <= -BADLY_READ
        }));
    }
    hand.leave_out(&unwanted);
}

/// A practice word with this letter in it.
fn word_with(letter: char, common: &[Vec<char>], chance: &mut Random) -> Vec<char> {
    if letter.is_lowercase() {
        let fitting: Vec<&Vec<char>> = common.iter().filter(|word| word.contains(&letter)).collect();
        if !fitting.is_empty() {
            return chance.choice(&fitting).clone();
        }
        return vec![chance.choice(&['a', 'e', 'o']), letter, chance.choice(&['a', 'e', 'o'])];
    }
    if letter.is_uppercase() {
        return std::iter::once(letter).chain(chance.choice(&["and", "en", "ore", "is"]).chars()).collect();
    }
    if letter.is_ascii_digit() {
        return vec![letter, chance.choice(&['0', '1', '2', '3', '4', '5', '6', '7', '8', '9'])];
    }
    let mut word = chance.choice(&common.iter().collect::<Vec<_>>()).clone();
    word.push(letter);
    word
}

/// Read a line of drawn words. For every word: the least certain letter of each of its samples.
fn read_back(hand: &Hand, reader: &Reader, words: &[Vec<char>], drawings: &[Drawing]) -> Vec<Vec<f64>> {
    let line = as_line(drawings.iter().map(|drawing| (&drawing.ink, drawing.base)), round(1.2 * hand.x_height) as usize);
    let (scores, _) = reader.scores(&line);
    let rows: Vec<&[f32]> = scores.rows().collect();
    let ids = reader.characters(words.join(&' ').into_iter());
    if rows.len() < ids.len() {
        return drawings.iter().map(|drawing| vec![0.0; drawing.samples.len()]).collect(); // too narrow to tell
    }
    let (spans, path) = best_path(&rows, &ids);
    let sure = certainties(&rows, &ids, &spans, &path);
    let mut position = 0;
    drawings.iter().map(|drawing| {
        let worst = drawing.samples.iter().map(|&sample| {
            let start = position;
            position += hand.samples[sample].letters.len();
            sure[start..position].iter().copied().fold(f64::MAX, f64::min)
        }).collect();
        position += 1; // the space
        worst
    }).collect()
}

/// Read common words back and note for each which samples must be avoided, until every letter is there.
pub fn repair_words(hand: &mut Hand, reader: &Reader, font: &BaseFont, progress: &mut dyn FnMut(f64)) {
    struct Word { letters: Vec<char>, repair: Repair, best: Option<(f64, Repair)>, is_open: bool }
    let mut seen = HashSet::new();
    let mut all: Vec<Word> = crate::letters::words(COMMON_WORDS).into_iter().filter(|word| seen.insert(word.clone()))
        .map(|letters| Word { letters, repair: Repair::default(), best: None, is_open: true }).collect();
    for attempt in 0..REPAIR_TRIES {
        let waiting: Vec<usize> = (0..all.len()).filter(|&i| all[i].is_open).collect();
        let lines = waiting.chunks(WORDS_PER_LINE);
        let count = lines.len();
        for (number, line) in lines.enumerate() {
            progress((attempt as f64 + number as f64 / count as f64) / REPAIR_TRIES as f64);
            let words: Vec<Vec<char>> = line.iter().map(|&i| all[i].letters.clone()).collect();
            let drawings: Vec<Drawing> = line.iter().map(|&i| draw_word(hand, font, &all[i].letters, 0, &all[i].repair, false)).collect();
            for ((&i, drawing), certainty) in line.iter().zip(&drawings).zip(read_back(hand, reader, &words, &drawings)) {
                let word = &mut all[i];
                let worst = certainty.iter().copied().fold(f64::MAX, f64::min);
                if word.best.as_ref().is_none_or(|best| worst > best.0) {
                    word.best = Some((worst, word.repair.clone()));
                }
                if worst > LOST {
                    word.is_open = false;
                    continue;
                }
                word.repair.samples.extend(drawing.samples.iter().zip(&certainty).filter(|(_, sure)| **sure <= LOST).map(|(&sample, _)| sample));
            }
        }
    }
    for word in all {
        if let Some((_, repair)) = word.best.filter(|(_, repair)| !repair.samples.is_empty()) {
            hand.repairs.push((word.letters.into_iter().collect(), repair));
        }
    }
}
