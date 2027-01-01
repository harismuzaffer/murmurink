//! From a page picture to its written lines, and the name and place of every letter on them: murmurink/handwriting/english/pages.py
//! once more. The limits were measured there, and its comments say how.
use super::words::{Word, WordList, name_words};
use crate::grid::{Grid, Sparse};
use crate::learning::{Problem, Splitter, clean_page, edit_distance};
use crate::numbers::{median, sum};
use crate::page::{InkPage, PALE, crop, guess_line_counts, line_centres, split_lines, turned};
use crate::reader::{Reader, Scores, best_path, certainties, highest};
use crate::threads::leave_if_stopped;
use crate::vision::{dilate, distance_inside_roughly, pieces, shear, shrink};
use std::rc::Rc;

const FEWEST_LETTERS: usize = 30;
const CLEAR_PAGE: f64 = 0.22; // doubt of the reader; certainly the right way up
const UNREADABLE: f64 = 0.42;
const FEW_WORDS: f64 = 0.2; // share of letters in known words
const HOPELESS: f64 = 0.50; // with another number of lines the page would not become clear either
const GLANCE: usize = 5; // lines that are read to see whether a turned page is worth reading
const WRONG_TEXT: f64 = 0.65; // share of letters that the reader reads differently from the given text
const LETTER: f64 = 10.0; // area of the smallest strokes that are surely writing, in squares of the pen width
const NEARBY: f64 = 15.0; // a dot is at most this far from other writing, in pen widths
const FAINT: f32 = 0.6; // a small mark that is nowhere darker than this is not from the pen
const LEANS: usize = 31; // slants that are tried, from LEAST_LEAN on in steps of LEAN_STEP
const LEAST_LEAN: f64 = -0.5; // columns to the right for each row upwards
const LEAN_STEP: f64 = 0.05;

/// Where a letter is. `certainty` is a log-probability: 0 is sure.
pub struct Place {
    pub letter: char,
    pub centre: f64,
    pub certainty: f64,
}

pub struct WrittenWord {
    pub text: Vec<char>,
    pub sure: bool, // whether these are certainly its letters
    pub places: Vec<Place>,
}

/// One line, with the slant of the hand taken out of its picture.
pub struct WrittenLine {
    pub ink: Sparse<f32>,
    pub words: Vec<WrittenWord>,
}

pub struct WrittenPage {
    pub lines: Vec<WrittenLine>,
    pub stroke: f64, // pen width
    pub darkness: f64,
    pub line_height: f64,
    pub slant: f64,
}

/// What the reader sees in a line, and columns of the line per step.
type Reading = Rc<(Scores, f64)>;

/// One way to split a page into lines, with what the reader sees in them.
struct Layout {
    lines: Vec<Sparse<f32>>,
    scores: Vec<Reading>,
    pitch: f64, // distance between lines
    doubt: f64, // how unsure the reader is, 0 for certain
    letters: usize,
}

impl Layout {
    /// What the reader reads on each line.
    fn read(&self, reader: &Reader) -> Vec<String> {
        self.scores.iter().map(|read| reader.read(read.0.rows())).collect()
    }

    /// How unlikely it is that this is the right way to split the page.
    fn cost(&self) -> f64 {
        // With too many lines, dots and tails land on lines of their own, which have hardly a letter.
        let is_empty = |read: &&Reading| read.0.rows().filter(|row| highest(row) != 0).count() < 3;
        let empty = self.scores.iter().filter(is_empty).count() as f64 / self.scores.len() as f64;
        // Lines that were taken together give few letters, however clear those are.
        self.doubt + 6.0 / self.letters as f64 + 0.5 * empty
    }
}

/// Shear a picture to the right, or with a negative slant to the left. Rows stay where they are.
fn lean(ink: &Grid<f32>, slant: f64) -> Grid<f32> {
    let height = ink.height as f64;
    let room = (slant.abs() * height).ceil() as usize + 1;
    let start = if slant > 0.0 { slant * height } else { 0.0 };
    shear(ink, slant as f32 as f64, start as f32 as f64, ink.width + room)
}

/// The slant that, taken out, makes the upright strokes stand in as few columns as possible.
fn find_slant(ink: &Grid<f32>) -> f64 {
    let half = |side: usize| crate::numbers::round(side as f64 * 0.5).max(1) as usize;
    let small = shrink(ink, half(ink.height), half(ink.width), (2.0, 2.0));
    let solid = small.map(|v| (v > 0.5) as u8 as f32);
    let uprightness = |slant: f64| -> u64 {
        let leaned = lean(&solid, -slant);
        let mut columns = vec![0u64; leaned.width];
        for row in leaned.rows() {
            row.iter().zip(&mut columns).for_each(|(&v, count)| *count += (v > 0.5) as u64);
        }
        columns.iter().map(|count| count * count).sum() // squared, because the long strokes of tall letters say most
    };
    let mut best = (LEAST_LEAN, 0);
    for i in 0..LEANS {
        let slant = LEAST_LEAN + i as f64 * LEAN_STEP;
        let upright = uprightness(slant);
        if i == 0 || upright > best.1 {
            best = (slant, upright);
        }
    }
    best.0
}

/// Find lines and letters. With an empty text the reader's own reading is used, corrected with a word list.
pub fn read_written_page(grey: Grid<u8>, text: &str, reader: &Reader, words: &WordList, progress: &mut dyn FnMut(f64)) -> Result<WrittenPage, Problem> {
    let mut page = clean_page(grey)?;
    drop_dirt(&mut page.ink, page.stroke);
    leave_if_stopped();
    let text: Vec<Vec<char>> = crate::letters::words(text);
    let InkPage { ink, stroke, darkness } = page;
    let layout = find_layout(ink, reader, words, progress, &text)?;
    let slants: Vec<f64> = layout.lines.iter().map(|line| find_slant(&line.unpack())).collect();
    let slant = median(&slants);
    let pictures: Vec<Sparse<f32>> = layout.lines.iter().map(|line| Sparse::pack(&crop(&lean(&line.unpack(), -slant)))).collect();
    let read: Vec<(Scores, f64)> = pictures.iter().map(|picture| {
        leave_if_stopped();
        reader.scores(&picture.unpack())
    }).collect();
    let named = if text.is_empty() {
        read.iter().map(|(scores, _)| name_words(reader, words, scores)).collect()
    } else {
        given_words(&read, &text, reader)?
    };
    let lines: Vec<WrittenLine> = pictures.into_iter().zip(&read).zip(named).map(|((ink, (scores, step)), words)| {
        let words = words.into_iter().map(|word| WrittenWord { places: locate(reader, scores, *step, &word), text: word.text, sure: word.sure });
        WrittenLine { ink, words: words.filter(|word| !word.places.is_empty()).collect() }
    }).collect();
    let sure: Vec<bool> = lines.iter().flat_map(|line| line.words.iter().map(|word| word.sure)).collect();
    let share = sure.iter().filter(|&&sure| sure).count() as f64 / sure.len().max(1) as f64;
    if share == 0.0 || share < FEW_WORDS {
        return Err(refusal(&text));
    }
    Ok(WrittenPage { lines, stroke, darkness, line_height: layout.pitch, slant })
}

fn refusal(text: &[Vec<char>]) -> Problem {
    if text.is_empty() { "unreadable_page" } else { "text_mismatch" }
}

/// Remove faint scraps and lone specks. A speck far below the last line would make that line's picture too high.
fn drop_dirt(ink: &mut Grid<f32>, stroke: f64) {
    let (labels, stats) = pieces(ink, |v| v > PALE, true);
    let is_writing: Vec<bool> = stats.iter().enumerate().map(|(i, s)| i > 0 && s[4] as f64 > LETTER * stroke * stroke).collect();
    if !is_writing.contains(&true) {
        return;
    }
    let away = distance_inside_roughly(&labels.map(|label| !is_writing[label as usize] as u8));
    let (mut darkest, mut nearest) = (vec![0f32; stats.len()], vec![f32::INFINITY; stats.len()]);
    for ((&label, &ink), &away) in labels.data.iter().zip(&ink.data).zip(&away.data).filter(|((label, _), _)| **label > 0) {
        let label = label as usize;
        darkest[label] = darkest[label].max(ink);
        nearest[label] = nearest[label].min(away);
    }
    let is_dirt: Vec<bool> = (0..stats.len()).map(|label| {
        label > 0 && !is_writing[label] && (darkest[label] < FAINT || nearest[label] as f64 > NEARBY * stroke)
    }).collect();
    // With its soft rim, which is paler than the marks themselves.
    let mut around = labels.map(|label| is_dirt[label as usize] as u8);
    dilate(&mut around, 5, 5);
    for ((ink, &label), &near) in ink.data.iter_mut().zip(&labels.data).zip(&around.data) {
        if near > 0 && (label == 0 || is_dirt[label as usize]) {
            *ink = 0.0;
        }
    }
}

/// Find the lines of the page, turning a sideways one. Refuses what is certainly not English.
fn find_layout(ink: Grid<f32>, reader: &Reader, words: &WordList, progress: &mut dyn FnMut(f64), text: &[Vec<char>]) -> Result<Layout, Problem> {
    let mut splitter = Splitter::new(reader, progress);
    let (mut best, mut lowest): (Option<(Layout, usize)>, f64) = (None, f64::INFINITY);
    for quarter_turns in [0, 1, 3, 2] {
        let found = if quarter_turns == 0 { best_count(&ink, &mut splitter, true) } else {
            best_count(&turned(&ink, quarter_turns), &mut splitter, false)
        };
        let Some(found) = found else { continue };
        let cost = found.cost() + 1.0 - words.share_in(&found.read(reader));
        if cost < lowest {
            (best, lowest) = (Some((found, quarter_turns)), cost);
        }
        if best.as_ref().is_some_and(|(best, _)| best.doubt < CLEAR_PAGE && lowest - best.cost() < 1.0 - FEW_WORDS) {
            break;
        }
    }
    let (mut best, turns) = best.ok_or(refusal(text))?;
    if turns > 0 { // a turned page was split with the first guess only
        best = best_count(&turned(&ink, turns), &mut splitter, true).unwrap_or(best);
    }
    if best.doubt > UNREADABLE || !text.is_empty() && misread(&best, text, reader) > WRONG_TEXT {
        return Err(refusal(text));
    }
    Ok(best)
}

/// Share of the letters that differ from the text.
fn misread(layout: &Layout, text: &[Vec<char>], reader: &Reader) -> f64 {
    let (read, wanted) = (layout.read(reader).concat().chars().filter(|c| !c.is_whitespace()).collect::<Vec<_>>(), text.concat());
    edit_distance(&read, &wanted) as f64 / read.len().max(wanted.len()).max(1) as f64
}

/// Try the likely numbers of lines and keep the one that reads most clearly.
fn best_count(ink: &Grid<f32>, splitter: &mut Splitter, thorough: bool) -> Option<Layout> {
    let guesses = guess_line_counts(ink);
    let mut guess = guesses[0];
    if !thorough {
        guess = guess.max(2); // two lines are often taken for one, and the other way round does no harm
        if split(ink, guess, splitter, true).doubt > HOPELESS {
            return None; // which makes a refusal quicker
        }
    }
    let mut counts = vec![guess];
    if thorough {
        counts.extend([guess + 1, guess.saturating_sub(1).max(1)]);
        counts.extend(guesses[1..].iter().take(2));
        counts.push(2 * guess);
    }
    let mut best: Option<Layout> = None;
    for (number, count) in crate::learning::once(&counts).into_iter().enumerate() {
        if number > 2 && best.as_ref().is_none_or(|best| best.doubt > HOPELESS) {
            break;
        }
        let layout = split(ink, count, splitter, false);
        // A later count must be clearly better: the first guess is right more often than the others.
        if layout.letters >= FEWEST_LETTERS && best.as_ref().is_none_or(|best| layout.cost() < best.cost() - 0.005) {
            best = Some(layout);
        }
    }
    best
}

/// Split a page into this many lines, or fewer if some are empty, and read them. A glance is for a few of them.
fn split(ink: &Grid<f32>, count: usize, splitter: &mut Splitter, glance: bool) -> Layout {
    let centres = line_centres(ink, count);
    let mut lines = split_lines(ink, &centres);
    splitter.expect(lines.len());
    if glance {
        let middle = lines.len().saturating_sub(GLANCE) / 2;
        lines = lines.into_iter().skip(middle).take(GLANCE).collect();
    }
    let scores: Vec<Reading> = lines.iter().map(|line| splitter.read(line)).collect();
    let seen: Vec<f32> = scores.iter().flat_map(|read| read.0.rows())
        .filter_map(|row| match highest(row) { 0 => None, best => Some(row[best]) }).collect();
    let steps: Vec<f64> = centres.windows(2).map(|pair| pair[1] as f64 - pair[0] as f64).collect();
    Layout {
        lines, scores,
        pitch: if steps.is_empty() { ink.height as f64 } else { median(&steps) },
        doubt: if seen.is_empty() { f64::INFINITY } else { -((sum(&seen) / seen.len() as f32) as f64) },
        letters: seen.len(),
    }
}

/// Spread a known text over the lines, by one alignment over all of them.
fn given_words(read: &[(Scores, f64)], text: &[Vec<char>], reader: &Reader) -> Result<Vec<Vec<Word>>, Problem> {
    let rows: Vec<&[f32]> = read.iter().flat_map(|(scores, _)| scores.rows()).collect();
    let flat = text.join(&' ');
    if rows.len() < 2 * flat.len() {
        return Err("text_mismatch"); // hardly more steps than letters
    }
    let (spans, _) = best_path(&rows, &reader.characters(flat.into_iter()));
    let ends: Vec<usize> = read.iter().scan(0, |end, (scores, _)| { *end += scores.height; Some(*end) }).collect();
    let (mut result, mut position): (Vec<Vec<Word>>, usize) = (read.iter().map(|_| Vec::new()).collect(), 0);
    for word in text {
        let own = &spans[position..][..word.len()];
        let middle = median(&own.iter().map(|(start, end)| (start + end) as f64 / 2.0).collect::<Vec<_>>());
        let line = ends.partition_point(|&end| end as f64 <= middle).min(read.len() - 1);
        let steps = read[line].0.height;
        let start = (ends[line] - steps) as i64;
        let first = (own[0].0 as i64 - 1 - start).max(0);
        let last = (own[own.len() - 1].1 as i64 + 1 - start).min(steps as i64 - 1);
        if last - first >= word.len() as i64 {
            result[line].push(Word { text: word.clone(), first: first as usize, last: last as usize, sure: true });
        }
        position += word.len() + 1;
    }
    Ok(result)
}

/// Place of each letter of a word on its line.
fn locate(reader: &Reader, scores: &Scores, step: f64, word: &Word) -> Vec<Place> {
    let ids = reader.characters(word.text.iter().copied());
    let rows: Vec<&[f32]> = (word.first..=word.last).map(|y| scores.row(y)).collect();
    if rows.len() < ids.len() {
        return Vec::new();
    }
    let (spans, path) = best_path(&rows, &ids);
    let sure = certainties(&rows, &ids, &spans, &path);
    word.text.iter().zip(spans).zip(sure).map(|((&letter, (start, end)), certainty)| {
        Place { letter, centre: ((start + end) as f64 / 2.0 + word.first as f64 + 0.5) * step, certainty }
    }).collect()
}
