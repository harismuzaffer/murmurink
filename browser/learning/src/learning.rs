//! Learn a hand from written pages: murmurink/handwriting/learning.py once more. The limits were measured there, and its
//! comments say how.
use crate::cutting::{Group, Hints, INK, Line, Part, Piece, cut_line, has_arm, row_at};
use crate::drawing::{Drawing, Placed, draw_word, gap, left_of, paste};
use crate::font::BaseFont;
use crate::grid::{Grid, Sparse};
use crate::letters::{Kind, Language, Letter, Side, clean, every_form, is_letter, is_mark, runs_left_to_right, words};
use crate::numbers::{Random, interpolate, median, median_f32, sum};
use crate::page::{InkPage, guess_line_counts, line_centres, read_page, split_lines, turned};
use crate::reader::{Found, Reader, Scores, best_path, highest};
use crate::samples::{Gaps, Hand, Mark, Repair, Sample, is_ink, joint_at, side_gap, with_mark};
use crate::threads::leave_if_stopped;
use crate::urdu;
use crate::vision::{Piece as Stroke, dilate, largest, pieces, to_byte};
use std::collections::hash_map::DefaultHasher;
use std::collections::{HashMap, HashSet};
use std::hash::{Hash, Hasher};
use std::rc::Rc;

const MIN_STROKE: f64 = 1.8; // thinner strokes mean that the picture has too few pixels
const MAX_INK_SHARE: f64 = 0.25; // no written page is covered by this much ink
const GOOD_READING: f64 = 0.25; // share of misread letters; no other line count needs a try
const GOOD_URDU_READING: f64 = 0.10; // its reader makes more mistakes, so one missed line of eight does not stand out
const WRONG_TEXT: f64 = 0.65;
const CLEAR_PAGE: f64 = 0.17; // doubt of the reader; certainly the right way up
const CLEAR_COUNT: f64 = 0.12; // above this, more line counts are tried
const SURE_COUNT: f64 = 0.10; // ends the search
const MUCH_CLEARER: f64 = 0.02; // another count must be this much better
const TIE: f64 = 0.005; // a smaller difference says nothing
const MISSED_LETTERS: f64 = 0.05; // doubt added for missed letters
const UNREADABLE: f64 = 0.30;
const FEWEST_LETTERS: usize = 30;
const ONLY_URDU: &str = "ٹڈڑںےۓگچپھژ"; // not ہ, ک and ی, which the reader also sees in Arabic words
const URDU_SHARE: f64 = 0.07; // of all letters
const GUESSWORK: f64 = -2.0; // usual certainty (a logarithm) of its letters
const FIRST_LINES: usize = 5; // from all over the page, to see whether it is in Latin letters
const MOSTLY: usize = 4; // so many times more Latin letters than Arabic ones: not an Arabic page
// Shares of the progress on one page
const CLEANED: f64 = 0.1;
const READ: f64 = 0.95;
const VOWEL_MARKS: f64 = 0.05; // harakat per letter
const MAX_CUT_COST: f64 = 1.1; // above this the cut does not go through a clean joining stroke
const FAMILY: usize = 4; // letters needed to tell which size is usual
const MAX_SAMPLES: usize = 8; // per letter form
const BORROWED_COST: f64 = 0.8; // a letter made from another letter's body
const UNTESTED_COST: f64 = 1.0;
const LOST: f64 = -2.5; // a letter read with less certainty than this is missing or wrong
const PRACTICE_LINES: usize = 80;
const PRACTICE_WORDS: usize = 8;
const REPAIR_TRIES: usize = 4;
const WORDS_PER_LINE: usize = 4; // reading single words would mostly read empty paper
const PRACTICE_LETTERS: &str = "ابتثجحخدذرزسشصضطظعغفقكلمنهويأإؤئ";
const PRACTICE_ENDINGS: [&str; 6] = ["", "", "", "ة", "ى", "لا"];
const SITTING: &str = "ابتثفكهطظدذ"; // their lowest point is on the writing line, whatever the hand
const COMMON_WORDS: &str = include_str!("../../../murmurink/handwriting/common_words.txt");
const MOST_SCORES: usize = 10_000_000; // numbers, 40 MB: what the splitter remembers

/// The code of a problem that the user can act on, as in murmurink/server/problems.py.
pub type Problem = &'static str;

/// Learns from one page after the other.
pub struct Learner {
    language: Language, // of the pages
    reader: Reader,
    writer: Option<Reader>, // for the language that the hand writes, if it is another one
    writes: Language,
    pub font: BaseFont,
    lines: Vec<Line>,
    pages: Vec<[f64; 3]>, // stroke, darkness and line height
}

impl Learner {
    /// `writer` is the reader of the language that the hand will write, if that is not the language of the pages: a page in
    /// Arabic can also give a hand for Urdu. None if one cannot be learned from the other.
    pub fn new(reader: Reader, writer: Option<Reader>, font: BaseFont) -> Option<Learner> {
        let (language, writes) = (reader.language, writer.as_ref().map_or(reader.language, |writer| writer.language));
        let fits = writer.is_none() || (language, writes) == (Language::Arabic, Language::Urdu);
        fits.then_some(Learner { language, reader, writer, writes, font, lines: Vec::new(), pages: Vec::new() })
    }

    /// Read one page and cut its lines into letters. A page with an empty text is read by the reader itself.
    /// `progress` gets the share of this page that is done.
    pub fn take_apart(&mut self, grey: Grid<u8>, text: &str, progress: &mut dyn FnMut(f64)) -> Result<(), Problem> {
        let written: Vec<Vec<char>> = words(text);
        let (page, layout) = if written.is_empty() {
            read_layout(grey, &self.reader, progress)?
        } else {
            find_layout(grey, text.lines().filter(|line| !line.trim().is_empty()).count(), &written, &self.reader, progress)?
        };
        let read = layout.read(&self.reader).concat();
        if self.language == Language::Urdu && written.is_empty() && !looks_urdu(&read) {
            return Err("unreadable_page");
        }
        let vowel_marks = has_vowel_marks(&read);
        let mut lines = Vec::new();
        for ((ink, words), read) in layout.lines.iter().zip(&layout.texts).zip(&layout.scores) {
            if !words.is_empty() {
                leave_if_stopped();
                let found = self.reader.locate(&read.0, read.1, words);
                let hints = Hints { language: self.language, vowel_marks, text_is_guessed: written.is_empty() };
                lines.push(cut_line(ink.unpack(), words, &found, page.stroke, &self.font, hints));
            }
        }
        if lines.iter().all(|line| line.groups.is_empty()) || written.is_empty() && is_guesswork(&lines) {
            return Err(if written.is_empty() { "unreadable_page" } else { "text_mismatch" });
        }
        self.lines.append(&mut lines);
        self.pages.push([page.stroke, page.darkness, layout.pitch]);
        Ok(())
    }

    /// Make a hand of all pages, and check it with the reader.
    pub fn finish(&mut self, progress: &mut dyn FnMut(f64)) -> Result<Hand, Problem> {
        let mut hand = make_hand(std::mem::take(&mut self.lines), &self.pages, &self.font, self.language, self.writes)?;
        let reader = self.writer.as_ref().unwrap_or(&self.reader);
        practise(&mut hand, reader, &self.font, &mut |done| progress(0.4 * done));
        repair_words(&mut hand, reader, &self.font, &mut |done| progress(0.4 + 0.6 * done));
        Ok(hand)
    }
}

// ---------- from page to lines ----------
/// What the reader sees in a line from left to right, and columns of the line per step.
type Reading = Rc<(Scores, f64)>;

/// One way to split a page into written lines.
struct Layout {
    lines: Vec<Sparse<f32>>,
    scores: Vec<Reading>,
    pitch: f64, // distance between lines
    texts: Vec<Vec<char>>, // the words on each line
}

impl Layout {
    /// What the reader reads on each line.
    fn read(&self, reader: &Reader) -> Vec<String> {
        self.scores.iter().map(|read| reader.read(read.0.rows().rev())).collect()
    }
}

/// Splits one page into different numbers of lines and reads them. A line that was read before is not read again.
pub struct Splitter<'a> {
    reader: &'a Reader,
    known: Vec<(u64, Reading)>, // the oldest one first
    progress: &'a mut dyn FnMut(f64),
    expected: usize, // lines, if the page is easy
    done: f64, // the progress
}

impl<'a> Splitter<'a> {
    pub fn new(reader: &'a Reader, progress: &'a mut dyn FnMut(f64)) -> Splitter<'a> {
        progress(CLEANED);
        Splitter { reader, known: Vec::new(), progress, expected: 0, done: CLEANED }
    }

    /// So many lines will be read at least, which only the progress needs to know.
    pub fn expect(&mut self, lines: usize) {
        self.expected = self.expected.max(lines);
    }

    /// Whether the page is clearly in Latin letters. The reader knows them, but only Arabic ones can be learned, and without
    /// this check it would try every direction and many line counts. A few lines tell; they need not be read again.
    fn is_latin(&mut self, ink: &Grid<f32>, count: usize) -> bool {
        let lines = split_lines(ink, &line_centres(ink, count));
        self.expect(lines.len());
        let first = lines.len().min(FIRST_LINES);
        let (mut latin, mut arabic) = (0, 0);
        for i in 0..first {
            let read = self.read(&lines[(2 * i + 1) * lines.len() / (2 * first)]);
            if doubt_of(std::slice::from_ref(&read)) < UNREADABLE {
                let letters = self.reader.read(read.0.rows().rev()).chars().filter(|&c| is_letter(c)).collect::<Vec<_>>();
                let from_the_left = letters.iter().filter(|&&c| runs_left_to_right(c)).count();
                (latin, arabic) = (latin + from_the_left, arabic + letters.len() - from_the_left);
            }
        }
        latin >= FEWEST_LETTERS && latin > MOSTLY * arabic
    }

    /// Split a page into this many lines, or fewer if some are empty.
    fn split(&mut self, ink: &Grid<f32>, count: usize) -> Layout {
        let centres = line_centres(ink, count);
        let steps: Vec<f64> = centres.windows(2).map(|pair| pair[1] as f64 - pair[0] as f64).collect();
        let pitch = if steps.is_empty() { ink.height as f64 } else { median(&steps) };
        let lines = split_lines(ink, &centres);
        let scores = lines.iter().map(|line| self.read(line)).collect();
        Layout { lines, scores, pitch, texts: Vec::new() }
    }

    pub fn read(&mut self, line: &Sparse<f32>) -> Reading {
        let ink = line.unpack();
        let mut hasher = DefaultHasher::new();
        (ink.height, ink.width).hash(&mut hasher);
        ink.data.iter().for_each(|v| v.to_bits().hash(&mut hasher));
        let key = hasher.finish();
        if let Some((_, reading)) = self.known.iter().find(|(known, _)| *known == key) {
            return reading.clone();
        }
        let reading = Rc::new(self.reader.scores(&ink));
        // How many lines there will be is not known: a page that is hard to read is split in other ways too. So each line
        // takes a share of what is left.
        self.done += (READ - self.done) * (1.0 - (-2.0 / self.expected.max(1) as f64).exp());
        (self.progress)(self.done);
        self.known.push((key, reading.clone()));
        while self.known.iter().map(|(_, reading)| reading.0.data.len()).sum::<usize>() > MOST_SCORES {
            self.known.remove(0);
        }
        reading
    }
}

/// Whether a page has enough of the letters that Arabic lacks. The reader for Urdu can read an Arabic page quite clearly.
fn looks_urdu(read: &str) -> bool {
    let count = |kind: fn(char) -> bool| read.chars().filter(|&c| kind(c)).count() as f64;
    count(|c| ONLY_URDU.contains(c)) >= URDU_SHARE * count(is_letter)
}

/// Whether hardly any letter can be found again where it was read, as on a page in Latin letters.
fn is_guesswork(lines: &[Line]) -> bool {
    let sure: Vec<f64> = lines.iter().flat_map(|line| &line.groups).flat_map(|group| &group.pieces).map(|piece| piece.certainty).collect();
    sure.iter().sum::<f64>() / (sure.len() as f64) < GUESSWORK
}

/// Whether most letters are Latin. The readers know those too, and see hardly any in Arabic and Urdu, even sideways.
fn is_latin(texts: &[Vec<char>]) -> bool {
    let letters: Vec<char> = texts.iter().flatten().copied().filter(|&c| is_letter(c)).collect();
    letters.iter().filter(|c| c.is_ascii()).count() as f64 > letters.len() as f64 / 2.0
}

/// Whether the page is written with harakat, judged by what the reader sees.
fn has_vowel_marks(read: &str) -> bool {
    let count = |kind: fn(char) -> bool| read.chars().filter(|&c| kind(c)).count() as f64;
    count(is_mark) > VOWEL_MARKS * count(is_letter)
}

/// The ink of a page. Refuses pictures that cannot be handwriting before spending time on them.
pub fn clean_page(grey: Grid<u8>) -> Result<InkPage, Problem> {
    let page = read_page(grey).ok_or("blank_page")?;
    let inked = page.ink.data.iter().filter(|&&v| v > INK).count();
    if inked as f64 / page.ink.data.len() as f64 > MAX_INK_SHARE {
        return Err("not_handwriting");
    }
    if page.stroke < MIN_STROKE {
        return Err("picture_too_small");
    }
    Ok(page)
}

/// Numbers without repetition, in the same order.
pub fn once(counts: &[usize]) -> Vec<usize> {
    let mut seen = Vec::new();
    for &count in counts {
        if !seen.contains(&count) {
            seen.push(count);
        }
    }
    seen
}

/// Find the lines of the page and the words on each, turning a sideways page if needed.
fn find_layout(grey: Grid<u8>, line_count: usize, text: &[Vec<char>], reader: &Reader,
               progress: &mut dyn FnMut(f64)) -> Result<(InkPage, Layout), Problem> {
    let page = clean_page(grey)?;
    let mut splitter = Splitter::new(reader, progress);
    for quarter_turns in [0, 1, 3, 2] {
        let other;
        let ink = if quarter_turns == 0 { &page.ink } else { other = turned(&page.ink, quarter_turns); &other };
        let guess = guess_line_counts(ink)[0];
        if splitter.is_latin(ink, guess) {
            break;
        }
        // Trying other line counts on a turned page as well would only make a refusal slower.
        // The usual mistakes of the guess are one line more or less, or two lines taken for one.
        let mut counts = vec![guess];
        if quarter_turns == 0 {
            counts.extend([line_count, guess + 1, guess.saturating_sub(1).max(1), 2 * guess]);
        }
        if let Some((mut layout, misread)) = lay_out(ink, text, &mut splitter, &once(&counts)) {
            if misread < WRONG_TEXT {
                layout.texts = break_into_lines(&layout.scores, text, reader)?;
                return Ok((page, layout));
            }
        }
    }
    Err("text_mismatch")
}

/// A page read without knowing its text.
struct PageReading {
    doubt: f64,
    letters: usize,
    quarter_turns: usize,
    layout: Layout,
}

/// Find the lines of the page and read the words on each, turning a sideways page if needed.
fn read_layout(grey: Grid<u8>, reader: &Reader, progress: &mut dyn FnMut(f64)) -> Result<(InkPage, Layout), Problem> {
    let page = clean_page(grey)?;
    let mut splitter = Splitter::new(reader, progress);
    let (mut best, mut doubts) = (None, Vec::new());
    for quarter_turns in [0, 1, 3, 2] {
        let ink = turned(&page.ink, quarter_turns);
        let guess = guess_line_counts(&ink)[0];
        if splitter.is_latin(&ink, guess) {
            return Err("unreadable_page");
        }
        let found = read_with_counts(&ink, quarter_turns, around(guess), &mut splitter);
        if found.as_ref().is_some_and(|found| found.doubt < UNREADABLE && is_latin(&found.layout.texts)) {
            return Err("unreadable_page"); // at once: trying other line counts on it took minutes
        }
        doubts.push((quarter_turns, found.as_ref().map_or(f64::INFINITY, |found| found.doubt)));
        best = clearer(best, found);
        if best.as_ref().is_some_and(|best| best.doubt < CLEAR_PAGE) {
            break;
        }
    }
    let doubt = best.as_ref().map_or(f64::INFINITY, |best| best.doubt);
    if doubt > CLEAR_COUNT {
        // The guess was probably wrong. Without a clear reading, the direction is not certain either.
        let mut directions: Vec<usize> = match &best {
            Some(best) if best.doubt < CLEAR_PAGE => vec![best.quarter_turns],
            _ => {
                doubts.sort_by(|a, b| a.1.total_cmp(&b.1));
                doubts.iter().take(2).map(|(turns, _)| *turns).collect()
            }
        };
        directions.sort(); // upright first, if it is one of them
        let mut other = None;
        for quarter_turns in directions {
            let ink = turned(&page.ink, quarter_turns);
            other = clearer(other, read_with_other_counts(&ink, quarter_turns, &mut splitter));
            if other.as_ref().is_some_and(|other| other.doubt < SURE_COUNT) {
                break;
            }
        }
        if best.is_none() || other.as_ref().is_some_and(|other| other.doubt < doubt - MUCH_CLEARER) {
            best = other;
        }
    }
    match best {
        Some(best) if best.doubt <= UNREADABLE => Ok((page, best.layout)),
        _ => Err("unreadable_page"),
    }
}

/// Read a page again when its lines were probably counted wrongly.
fn read_with_other_counts(ink: &Grid<f32>, quarter_turns: usize, splitter: &mut Splitter) -> Option<PageReading> {
    let guesses = guess_line_counts(ink);
    let mut best = None;
    for count in guesses[1..].iter().copied().take(2).chain([2 * guesses[0]]) { // the guess likes to take two lines for one
        best = clearer(best, read_with_counts(ink, quarter_turns, around(count), splitter));
        if best.as_ref().is_some_and(|best| best.doubt < SURE_COUNT) {
            break;
        }
    }
    best
}

/// A guessed number of lines and its neighbours: the guess is often one line off.
fn around(count: usize) -> Vec<usize> {
    once(&[count, count + 1, count.saturating_sub(1).max(1)])
}

/// The better one of two readings of a page. The first one wins a tie.
fn clearer(first: Option<PageReading>, second: Option<PageReading>) -> Option<PageReading> {
    let (Some(a), Some(b)) = (&first, &second) else { return first.or(second) };
    let most = a.letters.max(b.letters) as f64;
    let cost = |some: &PageReading| some.doubt + MISSED_LETTERS * (1.0 - some.letters as f64 / most);
    if cost(b) < cost(a) - TIE { second } else { first }
}

/// Split a page into each of these numbers of lines and keep the best reading, if any has enough letters.
fn read_with_counts(ink: &Grid<f32>, quarter_turns: usize, counts: Vec<usize>, splitter: &mut Splitter) -> Option<PageReading> {
    let mut best = None;
    for count in counts {
        let (layout, doubt) = read_lines(ink, count, splitter);
        let letters = layout.texts.iter().flatten().filter(|&&c| is_letter(c)).count();
        if letters >= FEWEST_LETTERS {
            best = clearer(best, Some(PageReading { doubt, letters, quarter_turns, layout }));
        }
        if quarter_turns > 0 && doubt > UNREADABLE {
            break; // other line counts will not help in a wrong direction, and make a refusal slower
        }
    }
    best
}

/// Split a page into this many lines and read them. Also returns the reader's doubt.
fn read_lines(ink: &Grid<f32>, count: usize, splitter: &mut Splitter) -> (Layout, f64) {
    let mut layout = splitter.split(ink, count);
    let texts = layout.read(splitter.reader);
    // A printed heading or a drawing between the lines is not learned.
    layout.texts = texts.iter().zip(&layout.scores).map(|(text, read)| {
        if doubt_of(std::slice::from_ref(read)) < UNREADABLE { words(&clean(text, splitter.reader.language)).join(&' ') } else { Vec::new() }
    }).collect();
    let doubt = doubt_of(&layout.scores);
    (layout, doubt)
}

/// How unsure the reader is of the letters it sees.
fn doubt_of(scores: &[Reading]) -> f64 {
    // Steps where the best guess is "no letter" say nothing about how well the letters are read.
    let letters: Vec<f32> = scores.iter().flat_map(|read| read.0.rows().rev())
        .filter_map(|row| match highest(row) { 0 => None, best => Some(row[best]) }).collect();
    if letters.is_empty() { f64::INFINITY } else { -((sum(&letters) / letters.len() as f32) as f64) }
}

/// Try line counts and keep the one whose lines read most like the text. Also returns the share of misread letters.
fn lay_out(ink: &Grid<f32>, text: &[Vec<char>], splitter: &mut Splitter, counts: &[usize]) -> Option<(Layout, f64)> {
    let wanted = text.concat();
    let good = match splitter.reader.language { Language::Urdu => GOOD_URDU_READING, _ => GOOD_READING };
    let mut best: Option<(Layout, f64)> = None;
    for &count in counts {
        let layout = splitter.split(ink, count);
        let read: Vec<char> = layout.read(splitter.reader).concat().chars().filter(|c| !c.is_whitespace()).collect();
        let misread = edit_distance(&read, &wanted) as f64 / read.len().max(wanted.len()).max(1) as f64;
        if !layout.lines.is_empty() && best.as_ref().is_none_or(|best| misread < best.1) {
            best = Some((layout, misread));
        }
        if best.as_ref().is_some_and(|best| best.1 < good) {
            break;
        }
    }
    best
}

/// Fewest letters to add, drop or change to turn one text into the other.
pub fn edit_distance(first: &[char], second: &[char]) -> usize {
    let mut row: Vec<usize> = (0..=second.len()).collect();
    for (count, letter) in first.iter().enumerate() {
        let mut diagonal = std::mem::replace(&mut row[0], count + 1);
        for (k, other) in second.iter().enumerate() {
            let change = diagonal + (letter != other) as usize;
            diagonal = row[k + 1];
            row[k + 1] = change.min(row[k] + 1).min(diagonal + 1);
        }
    }
    row[second.len()]
}

/// Split the words over the written lines, so that nobody has to type line breaks.
///
/// Read from right to left, the steps are in the order of the text. One alignment over all lines then shows where each
/// line ends.
fn break_into_lines(scores: &[Reading], text: &[Vec<char>], reader: &Reader) -> Result<Vec<Vec<char>>, Problem> {
    // The numbers run left to right on paper, so they are reversed to match the reversed steps.
    let as_written = |word: &Vec<char>| -> Vec<char> {
        if word.iter().all(|&c| crate::letters::is_digit(c)) { word.iter().rev().copied().collect() } else { word.clone() }
    };
    let flat = text.iter().map(as_written).collect::<Vec<_>>().join(&' ');
    let rows: Vec<&[f32]> = scores.iter().flat_map(|read| read.0.rows().rev()).collect();
    if rows.len() < flat.len() {
        return Err("text_mismatch"); // fewer steps than letters
    }
    let (spans, _) = best_path(&rows, &reader.characters(flat.into_iter()));
    let ends: Vec<f64> = scores.iter().scan(0, |end, read| { *end += read.0.height; Some(*end as f64) }).collect();
    let (mut on_line, mut position) = (vec![Vec::new(); scores.len()], 0);
    for word in text {
        let middles: Vec<f64> = spans[position..][..word.len()].iter().map(|(start, end)| (start + end) as f64 / 2.0).collect();
        let middle = median(&middles);
        let line = ends.partition_point(|&end| end <= middle).min(scores.len() - 1);
        on_line[line].push(word.clone());
        position += word.len() + 1;
    }
    Ok(on_line.into_iter().map(|words| words.join(&' ')).collect())
}

// ---------- from lines to samples ----------
type ByLetters = Vec<(Vec<Letter>, Vec<Sample>)>;

/// Collect samples of every letter form, with a first guess of how good each one is.
fn make_hand(mut lines: Vec<Line>, pages: &[[f64; 3]], font: &BaseFont, language: Language, writes: Language) -> Result<Hand, Problem> {
    let size = letter_size(&lines, font)?;
    let sways: Vec<f64> = lines.iter_mut().map(|line| level_baseline(line, font, size.1)).collect();
    let usual = |k: usize| median(&pages.iter().map(|page| page[k]).collect::<Vec<_>>());
    let (stroke, darkness, line_height) = (usual(0), usual(1), usual(2));
    let (letter_gaps, word_gaps) = measure_gaps(&lines);
    let mut hand = Hand {
        language: writes, stroke, line_height, darkness, font_size: size, sway: median(&sways).min(stroke),
        letter_gaps: Gaps::new(letter_gaps, stroke), word_gaps: Gaps::new(word_gaps, 6.0 * stroke),
        samples: Vec::new(), order: Vec::new(), options: HashMap::new(), repairs: Vec::new(),
    };
    leave_out_misnamed(&mut lines);
    if language == Language::Urdu {
        urdu::doubt_cuts(&mut lines, size.1, stroke, font);
        urdu::doubt_names(&mut lines);
    }
    let mut taken = Taken { own: Vec::new(), bodies: Vec::new(), marks: Vec::new() };
    for line in lines {
        let pictures = line.unpacked();
        for group in &line.groups {
            taken.collect(&line.around(&pictures, group), &hand, font);
        }
    }
    let Taken { mut own, mut bodies, marks } = taken;
    if writes != language {
        (own, bodies) = (urdu::as_urdu(own), urdu::as_urdu(bodies));
    }
    let marks: Vec<(Kind, Vec<Mark>)> = marks.into_iter().map(|(kind, some)| (kind, most_usual(some))).collect();
    for (letters, some) in own.iter_mut().chain(&mut bodies) {
        rate(some, if letters.len() == 1 { Some(letters[0]) } else { None }, &hand, font);
    }
    for (letters, some) in own {
        for sample in best_of(some) {
            hand.add(&letters, sample);
        }
    }
    fill_in(&mut hand, bodies, &marks, font);
    Ok(hand)
}

/// The marks whose amount of ink is most like the others'.
fn most_usual(mut marks: Vec<Mark>) -> Vec<Mark> {
    let ink = |mark: &Mark| sum(&mark.ink.data.iter().map(|&v| v as f32 / 255.0).collect::<Vec<_>>());
    let typical = median_f32(marks.iter().map(ink).collect());
    marks.sort_by_cached_key(|mark| (ink(mark) - typical).abs().to_bits()); // bits of positive numbers sort like them
    marks.truncate(MAX_SAMPLES);
    marks
}

/// Mark letters of a very different size than most of their family, so that they are not learned.
///
/// When a page is read without its text, the reader can overlook a letter or invent one, so that the wrong ink gets the
/// name. It makes the same mistake when it checks the sample later.
fn leave_out_misnamed(lines: &mut [Line]) {
    let mut sizes: HashMap<Letter, Vec<(f64, f64)>> = HashMap::new();
    let mut places = Vec::new();
    for (l, line) in lines.iter_mut().enumerate() {
        let (guessed, stroke) = (line.text_is_guessed, line.stroke);
        for (g, group) in line.groups.iter_mut().enumerate() {
            for k in 0..group.pieces.len() {
                let (Some(own), letter) = (group.owner.bounds(k), group.pieces[k].letter) else { continue };
                if letter.is("کگ") || guessed && letter.is("ك") && has_arm(&letter) {
                    group.pieces[k].misnamed = !shows_arm(group, k, stroke);
                }
                if letter.is_arabic() && letter.alef.is_none() {
                    let size = ((own[3] - own[2]) as f64, (own[1] - own[0]) as f64);
                    sizes.entry(letter.family()).or_default().push(size);
                    if guessed {
                        places.push((letter.family(), (l, g, k), size));
                    }
                }
            }
        }
    }
    for (family, (l, g, k), size) in places {
        let some = &sizes[&family];
        if some.len() >= FAMILY {
            let usual = usual_size(some);
            let (wide, high) = ((size.0 / usual.0).ln().abs(), (size.1 / usual.1).ln().abs());
            // Joining strokes and quick writing change the width a lot, but the height only a little.
            if wide > 2.5f64.ln() || high > 1.7f64.ln() {
                lines[l].groups[g].pieces[k].misnamed = true;
            }
        }
    }
}

fn usual_size(sizes: &[(f64, f64)]) -> (f64, f64) {
    let (wide, tall): (Vec<f64>, Vec<f64>) = sizes.iter().copied().unzip();
    (median(&wide), median(&tall))
}

/// Whether the upper part of a letter is wider than the stem of a lam, which a kaf without its arm looks like.
fn shows_arm(group: &Group, piece: usize, stroke: f64) -> bool {
    let grid = &group.owner.grid;
    let own = |v: u8| v as usize == piece + 1;
    let Some([top, bottom, _, _]) = grid.bounds(own) else { return false };
    let upper = grid.part(top, top + ((0.4 * (bottom - top) as f64) as usize).max(1), 0, grid.width);
    upper.bounds(own).is_some_and(|[_, _, left, right]| (right - left) as f64 > 3.3 * stroke)
}

/// Usual width and height of the writer's letters relative to the base font.
fn letter_size(lines: &[Line], font: &BaseFont) -> Result<(f64, f64), Problem> {
    let mut sizes: HashMap<Letter, Vec<(f64, f64)>> = HashMap::new();
    for group in lines.iter().flat_map(|line| &line.groups) {
        for (k, piece) in group.pieces.iter().enumerate().filter(|(_, p)| p.letter.is_arabic() && p.letter.alef.is_none()) {
            if let Some([top, bottom, left, right]) = group.owner.bounds(k) {
                sizes.entry(piece.letter).or_default().push(((right - left) as f64, (bottom - top) as f64));
            }
        }
    }
    let ratios: Vec<(f64, f64)> = sizes.iter().filter_map(|(letter, some)| {
        let ([width, height, _], usual) = (font.shape(letter).body?, usual_size(some));
        Some((usual.0 / width, usual.1 / height))
    }).collect();
    if ratios.is_empty() { Err("text_mismatch") } else { Ok(usual_size(&ratios)) }
}

/// Move the writing line to where the letters that sit on it really end. Returns how much it sways.
///
/// The first estimate is a gentle curve. It is off near the ends of a sloping line, which would later make letters float.
fn level_baseline(line: &mut Line, font: &BaseFont, tall: f64) -> f64 {
    let mut found = Vec::new();
    for group in &line.groups {
        for (k, Piece { letter, .. }) in group.pieces.iter().enumerate() {
            if !letter.is(SITTING) || letter.is("بتثفك") && !letter.joined_left {
                continue;
            }
            if let (Some([_, bottom, left, right]), Some(body)) = (group.owner.bounds(k), font.shape(letter).body) {
                let place = (left + right) as f64 / 2.0;
                found.push((place, (bottom - 1) as f64 - line.baseline_at(place) - body[2] * tall));
            }
        }
    }
    if found.len() < 4 {
        return 0.0;
    }
    found.sort_by(|a, b| a.0.total_cmp(&b.0));
    let (places, errors): (Vec<f64>, Vec<f64>) = found.into_iter().unzip();
    // The median of the neighbours ignores a letter that was cut or read wrongly.
    let local: Vec<f64> = (0..errors.len()).map(|i| median(&errors[i.saturating_sub(2)..(i + 3).min(errors.len())])).collect();
    let moves = interpolate((0..line.baseline.len()).map(|x| x as f64), &places, &local);
    line.baseline.iter_mut().zip(moves).for_each(|(row, by)| *row += by);
    let middle = local.iter().sum::<f64>() / local.len() as f64;
    (local.iter().map(|v| (v - middle).powi(2)).sum::<f64>() / local.len() as f64).sqrt()
}

/// Room between neighbouring groups inside a word, and between words.
fn measure_gaps(lines: &[Line]) -> (Vec<f64>, Vec<f64>) {
    let (mut inside, mut between) = (Vec::new(), Vec::new());
    for line in lines {
        let labels = line.unpacked().labels;
        for pair in line.groups.windows(2) {
            let (right, left) = (&pair[0], &pair[1]);
            let ends = |group: &Group| (group.pieces[group.pieces.len() - 1].left, group.pieces[0].right);
            let start = (ends(right).0.min(ends(left).0) - 2).max(0) as usize;
            let end = ((ends(right).1.max(ends(left).1) + 2) as usize).min(labels.width);
            let is_of = |group: &Group, label: i32| group.labels.contains(&(label as usize));
            let first: Vec<_> = labels.rows().map(|row| row[start..end].iter().position(|&v| v > 0 && is_of(right, v)).map(|x| x as i64)).collect();
            let last: Vec<_> = labels.rows().map(|row| row[start..end].iter().rposition(|&v| v > 0 && is_of(left, v)).map(|x| x as i64)).collect();
            if let Some(room) = side_gap(&first, &last, line.stroke).filter(|_| left.word - right.word <= 1) {
                if right.word == left.word { &mut inside } else { &mut between }.push(room as f64);
            }
        }
    }
    (inside, between)
}

/// Samples and marks as they are found, in this order.
struct Taken {
    own: ByLetters,
    bodies: ByLetters,
    marks: Vec<(Kind, Vec<Mark>)>,
}

/// Adds to the list of a key, which may be new.
fn put<K: PartialEq, V>(all: &mut Vec<(K, Vec<V>)>, key: K, value: V) {
    match all.iter_mut().find(|(known, _)| *known == key) {
        Some((_, some)) => some.push(value),
        None => all.push((key, vec![value])),
    }
}

impl Taken {
    /// Take a sample of every run of letters in the group, and the bare body of every letter.
    fn collect(&mut self, part: &Part, hand: &Hand, font: &BaseFont) {
        let all = &part.group.pieces;
        for i in 0..all.len() {
            for j in i..all.len() {
                let pieces = &all[i..=j];
                let (first, last) = (&pieces[0], &pieces[j - i]);
                if pieces.iter().any(|p| p.misnamed) || first.right_cost.max(last.left_cost) > MAX_CUT_COST {
                    continue;
                }
                // One wrong letter spoils the whole run, so the worst letter counts.
                let doubt = pieces.iter().map(|p| (-p.certainty).min(4.0)).fold(f64::MIN, f64::max);
                let cost = 0.3 * (first.right_cost + last.left_cost) + 0.4 * doubt;
                let complete = |p: &Piece| !p.marks.is_empty() || p.letter.mark().is_none();
                if pieces.iter().all(|p| complete(p) || p.letter.may_lack_mark()) {
                    let marks: Vec<usize> = pieces.iter().flat_map(|p| p.marks.iter().copied()).collect();
                    if let Some(sample) = take_sample(part, i, j, &marks, cost).filter(|s| !is_unclear(s, hand, font)) {
                        put(&mut self.own, sample.letters.clone(), sample);
                    }
                }
                // A dot that touches the body would be carried over to another letter, so skip those bodies.
                if i == j && first.letter.is_arabic() && complete(first) {
                    let Some(mut body) = take_sample(part, i, i, &[], cost) else { continue };
                    body.letters = vec![first.letter.family()];
                    if !is_unclear(&body, hand, font) {
                        put(&mut self.bodies, body.letters.clone(), body);
                    }
                    if let Some((side, kind)) = first.letter.mark() {
                        put(&mut self.marks, kind, take_mark(part, i, side));
                    }
                }
            }
        }
    }
}

/// Which pixels belong to some strokes and the soft rim around them, but not to their neighbours.
fn with_rim(keep: &Grid<u8>, labels: &Grid<i32>) -> Grid<u8> {
    let mut rim = keep.clone();
    dilate(&mut rim, 5, 5);
    for ((rim, &keep), &label) in rim.data.iter_mut().zip(&keep.data).zip(&labels.data) {
        *rim = (*rim > 0 && (label == 0 || keep > 0)) as u8;
    }
    rim
}

/// The ink where a mask is set, in 256 levels.
fn ink_under(mask: &Grid<u8>, ink: &Grid<f32>, [top, bottom, left, right]: [usize; 4]) -> Grid<u8> {
    let mut out = Grid::new(bottom - top, right - left);
    for y in top..bottom {
        for x in left..right {
            if mask[(y, x)] > 0 {
                out[(y - top, x - left)] = to_byte(ink[(y, x)] * 255.0);
            }
        }
    }
    out
}

/// Copy the ink of letters i to j of a group. None if the cuts are not usable.
fn take_sample(part: &Part, i: usize, j: usize, marks: &[usize], cost: f64) -> Option<Sample> {
    let Part { pictures, group, baseline, stroke } = part;
    let (first, last) = (&group.pieces[i], &group.pieces[j]);
    let (height, width) = (pictures.ink.height, pictures.ink.width);
    let (mut body, mut others) = (Grid::<u8>::new(height, width), Grid::<u8>::new(height, width));
    for y in 0..height {
        for x in 0..width {
            let owner = group.owner.at(y, x) as usize;
            let inside = owner > i && owner <= j + 1;
            body[(y, x)] = inside as u8;
            others[(y, x)] = (owner > 0 && !inside) as u8;
        }
    }
    let body_box = body.bounds(|v| v > 0)?.map(|v| v as i64);
    // A clean joint severs one stroke. Two mean that the letters are stacked, as in a tall lam-meem, and that a stub of
    // the neighbour is still attached. Such letters are only usable together.
    if last.letter.joined_left && severed(&body, &others, last.left, last.left - 1) > 1 {
        return None;
    }
    if first.letter.joined_right && severed(&body, &others, first.right - 1, first.right) > 1 {
        return None;
    }
    let mut keep = body.clone();
    for (keep, &label) in keep.data.iter_mut().zip(&pictures.labels.data) {
        *keep |= (label > 0 && marks.contains(&(label as usize))) as u8;
    }
    let [top, bottom, left, right] = keep.bounds(|v| v > 0)?;
    let (top, bottom) = (top.saturating_sub(2), (bottom + 2).min(height));
    let left_edge = if last.letter.joined_left { last.left } else { (body_box[2] - 2).max(0) };
    let right_edge = if first.letter.joined_right { first.right } else { body_box[3] + 2 };
    let (left, right) = (left_edge.min(left as i64), right_edge.max(right as i64).min(width as i64));
    let right_edge = right_edge.min(right);
    // Take the soft rim of the kept strokes, but no ink of their neighbours.
    let mut rim = with_rim(&keep, &pictures.labels);
    for y in 0..height {
        let beyond = |x: i64| first.letter.joined_right && x >= right_edge || last.letter.joined_left && x < left_edge;
        for x in (0..width).filter(|&x| beyond(x as i64)) {
            rim[(y, x)] &= keep[(y, x)];
        }
    }
    let base = row_at(baseline, (left_edge + right_edge) as f64 / 2.0) - top as f64;
    let solid = body.part(top, bottom, 0, width);
    let edge = |from: i64, to: i64| joint_at(&solid, from.max(0) as usize, to.max(0) as usize, base);
    let exit = if last.letter.joined_left { Some(edge(left_edge + 1, left_edge + 3)?) } else { None };
    let entry = match first.letter.joined_right {
        false => None,
        // The tail of a last ے passes here too; the joint is the stroke that goes on in the letter before.
        true if last.letter.turns_back() => {
            let goes_on = |y: usize| (y.max(1) - 1..=(y + 1).min(solid.height - 1)).any(|y| {
                right_edge < width as i64 && others[(y + top, right_edge as usize)] > 0
            });
            let mut joint = solid.part(0, solid.height, (right_edge - 2).max(0) as usize, right_edge as usize);
            (0..joint.height).filter(|&y| !goes_on(y)).for_each(|y| joint.row_mut(y).fill(0));
            Some(joint_at(&joint, 0, joint.width, base)?)
        }
        true => Some(edge(right_edge - 2, right_edge)?),
    };
    // A steep stroke at the cut is a tall wall that cannot be joined to anything.
    if [entry, exit].iter().flatten().any(|(top, bottom)| bottom - top > 2.2 * stroke) {
        return None;
    }
    Some(Sample {
        // An opening bracket is stored by its shape, which is how it is looked up for drawing.
        letters: group.pieces[i..=j].iter().map(|p| p.letter.mirrored()).collect(),
        ink: ink_under(&rim, &pictures.ink, [top, bottom, left as usize, right as usize]),
        base, entry, exit, right_pad: (right - right_edge) as usize, left_pad: (left_edge - left) as usize,
        cost, from_font: false, tests: Vec::new(),
    })
}

/// Number of strokes that cross from a sample into its neighbour at the cut.
fn severed(body: &Grid<u8>, others: &Grid<u8>, inside: i64, outside: i64) -> usize {
    if inside.min(outside) < 0 || inside.max(outside) >= body.width as i64 {
        return 0;
    }
    let crossing: Vec<u8> = (0..body.height).map(|y| body[(y, inside as usize)] & others[(y, outside as usize)]).collect();
    crate::vision::runs_in(&crossing).len()
}

/// Copy a letter's dots, with their place relative to the letter's body.
fn take_mark(part: &Part, k: usize, side: Side) -> Mark {
    let Part { pictures, group, .. } = part;
    let body = group.owner.bounds(k).expect("a sample was taken of this letter").map(|v| v as i64);
    let mask = pictures.labels.map(|label| (label > 0 && group.pieces[k].marks.contains(&(label as usize))) as u8);
    let own = mask.bounds(|v| v > 0).expect("a mark is a stroke of the line");
    let area = [own[0].saturating_sub(2), (own[1] + 2).min(mask.height), own[2].saturating_sub(2), (own[3] + 2).min(mask.width)];
    let (mut columns, mut count) = (0, 0);
    for row in mask.rows() {
        row.iter().enumerate().filter(|(_, v)| **v > 0).for_each(|(x, _)| { columns += x; count += 1 });
    }
    let room = match side {
        Side::Above => body[0] - (own[1] as i64 - 1),
        Side::Below => own[0] as i64 - (body[1] - 1),
    };
    Mark {
        ink: ink_under(&with_rim(&mask, &pictures.labels), &pictures.ink, area),
        gap: room as f64,
        shift: columns as f64 / count as f64 - (body[2] + body[3] - 1) as f64 / 2.0,
        side,
    }
}

/// Charge samples of one key for being unusual, or smaller than the letter can be.
fn rate(samples: &mut [Sample], letter: Option<Letter>, hand: &Hand, font: &BaseFont) {
    let sizes: Vec<(f64, f64)> = samples.iter().map(|s| (s.ink.width as f64, s.ink.height as f64)).collect();
    let usual = usual_size(&sizes);
    let shape = letter.and_then(|letter| Some((letter, font.shape(&letter).body?)));
    if let Some((letter, body)) = shape.filter(|(letter, _)| !letter.joined_right && !letter.joined_left) {
        settle(samples, letter, body[2] * hand.font_size.1, hand.stroke);
    }
    for (sample, (width, height)) in samples.iter_mut().zip(sizes) {
        sample.cost += (width / usual.0).ln().abs() + (height / usual.1).ln().abs();
        if let Some((_, body)) = shape.filter(|(letter, _)| letter.is_arabic()) {
            // A piece far smaller than its letter has probably lost a part to a wrong cut.
            let real = [width - (sample.left_pad + sample.right_pad) as f64, body_height(sample) as f64];
            for (real, expected) in real.into_iter().zip([body[0] * hand.font_size.0, body[1] * hand.font_size.1]) {
                sample.cost += 1.5 * ((expected / real.max(1.0)).ln() - 0.35).max(0.0);
            }
        }
    }
}

/// Height of the largest stroke, which leaves out the dots.
fn body_height(sample: &Sample) -> i32 {
    largest_stroke(sample)[3]
}

fn largest_stroke(sample: &Sample) -> Stroke {
    let (_, stats) = pieces(&sample.ink, is_ink, true);
    largest(&stats).map_or([0; 5], |number| stats[number])
}

/// Whether a single letter lacks its tooth or head, as in quick writing, or is a comma taken for a hamza.
///
/// The reader guesses such a letter from the rest of the word, so its check does not notice.
fn is_unclear(sample: &Sample, hand: &Hand, font: &BaseFont) -> bool {
    if !sample.ink.data.iter().any(|&v| is_ink(v)) {
        return true; // only the faint edge of a stroke
    }
    let [letter] = sample.letters[..] else { return false };
    if letter.is("ء") {
        let Some([_, height, reach]) = font.shape(&letter).body else { return false };
        let [_, top, _, own_height, _] = largest_stroke(sample).map(f64::from);
        let hangs = top + own_height - sample.base > reach * hand.font_size.1 + 1.5 * hand.stroke;
        return hangs || own_height < 0.6 * height * hand.font_size.1;
    }
    match (letter.joined_right, letter.joined_left) {
        (false, _) => false,
        (true, true) => letter.family().is("ب") && (body_height(sample) as f64) < 2.2 * hand.stroke,
        (true, false) => letter.family().is("ى") && is_bowl(sample, hand.stroke),
    }
}

/// Many hands write في with a ya that is a bare bowl. After another letter it looks like nothing is there. A full ya has
/// its head above the bowl, so some columns cross two strokes.
fn is_bowl(sample: &Sample, stroke: f64) -> bool {
    let [_, top, _, height, _] = largest_stroke(sample).map(|v| v as usize);
    let crossed = (0..sample.ink.width).filter(|&x| {
        let column: Vec<u8> = (top..top + height).map(|y| is_ink(sample.ink[(y, x)]) as u8).collect();
        crate::vision::runs_in(&column).len() >= 2
    });
    (crossed.count() as f64) < stroke
}

/// Keep lone letters from floating: how far they reach below the line should agree between samples.
fn settle(samples: &mut [Sample], letter: Letter, font_reach: f64, stroke: f64) {
    let reach: Vec<f64> = samples.iter().map(|sample| {
        let bottom = if letter.mark().is_some_and(|(side, _)| side == Side::Below) {
            let [_, top, _, height, _] = largest_stroke(sample);
            (top + height) as f64
        } else { // the largest stroke can be a hamza, when the letter itself is in two parts
            sample.ink.bounds(is_ink).map_or(0.0, |own| own[1] as f64)
        };
        bottom - sample.base
    }).collect();
    // The base font votes twice, so that a single wrong sample cannot define the letter.
    let usual = median(&[&reach[..], &[font_reach, font_reach]].concat());
    for (sample, own) in samples.iter_mut().zip(reach) {
        sample.base += own - own.clamp(usual - stroke, usual + stroke);
    }
}

fn best_of(mut samples: Vec<Sample>) -> Vec<Sample> {
    samples.sort_by(|a, b| a.cost.total_cmp(&b.cost));
    samples.truncate(MAX_SAMPLES);
    samples
}

/// Give letter forms with few samples of their own a borrowed body with other dots, and the base font.
fn fill_in(hand: &mut Hand, bodies: ByLetters, marks: &[(Kind, Vec<Mark>)], font: &BaseFont) {
    let families: urdu::Families = bodies.into_iter().map(|(key, some)| (key, best_of(some))).collect();
    let forms = every_form(hand.language);
    for &letter in &forms {
        hand.expect(&[letter]);
        if hand.options[&vec![letter]].len() < 2 {
            let fitting = letter.mark().and_then(|(_, kind)| marks.iter().find(|(known, _)| *known == kind));
            for body in families.get(&vec![letter.family()]).into_iter().flatten() {
                if let Some(mut sample) = with_mark(body, letter, fitting.map_or(&[], |(_, some)| some), hand.stroke) {
                    sample.cost += BORROWED_COST;
                    hand.add(&[letter], sample);
                }
            }
        }
    }
    if hand.language == Language::Urdu {
        urdu::add_built(hand, &families, marks, font);
    }
    for letter in forms {
        let sample = hand.font_sample(letter, font);
        hand.add(&[letter], sample);
    }
}

// ---------- checking with the reader ----------
/// Write practice lines, read them back, and charge the samples that the reader cannot read.
///
/// Practice words are random letters: in real words the reader guesses from the context, and would accept a kaf that
/// looks like a lam.
fn practise(hand: &mut Hand, reader: &Reader, font: &BaseFont, progress: &mut dyn FnMut(f64)) {
    let mut chance = Random::new(1);
    let lines = match hand.language { Language::Urdu => urdu::PRACTICE_LINES, _ => PRACTICE_LINES };
    for number in 0..lines {
        progress(number as f64 / lines as f64);
        let is_untested = |key: &&Vec<Letter>| hand.options[*key].iter().any(|&s| hand.samples[s].tests.is_empty());
        let untested: Vec<&Vec<Letter>> = hand.order.iter().filter(is_untested).collect();
        let aimed = chance.sample(untested.len(), untested.len().min(PRACTICE_WORDS * 3 / 4));
        let mut words: Vec<Vec<char>> = aimed.into_iter().map(|i| word_around(untested[i], &mut chance)).collect();
        while words.len() < PRACTICE_WORDS {
            words.push(random_word(&mut chance, hand.language));
        }
        let drawings: Vec<Drawing> = words.iter().map(|word| draw_word(hand, font, word, number, &Repair::default(), true)).collect();
        for (drawing, certainty) in drawings.iter().zip(read_back(hand, reader, &words, &drawings)) {
            for (&sample, sure) in drawing.samples.iter().zip(certainty) {
                hand.samples[sample].tests.push(sure.max(-6.0));
            }
        }
    }
    for some in hand.options.values_mut() {
        for &sample in some.iter() {
            let Sample { tests, cost, .. } = &mut hand.samples[sample];
            *cost += if tests.is_empty() { UNTESTED_COST } else { -tests.iter().sum::<f64>() / tests.len() as f64 };
        }
        // A sample that costs much more than the best one is never chosen.
        let limit = some.iter().map(|&s| hand.samples[s].cost).fold(f64::MAX, f64::min) + 6.0;
        some.retain(|&s| hand.samples[s].cost <= limit);
    }
}

/// Read a line of drawn words. For every word: the least certain letter of each of its samples.
fn read_back(hand: &Hand, reader: &Reader, words: &[Vec<char>], drawings: &[Drawing]) -> Vec<Vec<f64>> {
    let (ink, base) = write_line(hand, drawings);
    let found = reader.find(&as_line(ink, base, hand.line_height), &words.join(&' '));
    let mut start = 0;
    words.iter().zip(drawings).map(|(word, drawing)| {
        start += word.len() + 1;
        worst_per_sample(hand, &drawing.samples, &found[start - word.len() - 1..])
    }).collect()
}

/// Put words next to each other with this writer's usual space.
fn write_line(hand: &Hand, drawings: &[Drawing]) -> (Grid<f32>, f64) {
    let (mut chance, mut placed) = (Random::new(1), Vec::<Placed>::new());
    for Drawing { ink, base, .. } in drawings {
        let x = match placed.last() {
            Some(before) => left_of(before, ink, *base, gap(&hand.word_gaps, &mut chance), hand.stroke),
            None => 0,
        };
        placed.push(Placed { ink: ink.clone(), x, base: *base });
    }
    paste(&placed)
}

/// The least certain letter of each sample. `found` starts at the first letter of the first sample.
fn worst_per_sample(hand: &Hand, samples: &[usize], found: &[Found]) -> Vec<f64> {
    let mut rest = found.iter();
    samples.iter().map(|&sample| {
        let length = hand.samples[sample].letters.iter().map(Letter::len).sum();
        rest.by_ref().take(length).map(|f| f.certainty).fold(f64::MAX, f64::min)
    }).collect()
}

fn pick(chance: &mut Random, letters: &str) -> char {
    chance.choice(&letters.chars().collect::<Vec<_>>())
}

/// A practice word that contains these letters in the same joining forms.
fn word_around(letters: &[Letter], chance: &mut Random) -> Vec<char> {
    let mut word: Vec<char> = letters.iter().flat_map(Letter::characters).collect();
    if letters[0].joined_right {
        word.insert(0, pick(chance, "بسعفمل"));
    }
    if letters[letters.len() - 1].joined_left {
        word.push(pick(chance, "بسعفمن"));
    }
    word
}

fn random_word(chance: &mut Random, language: Language) -> Vec<char> {
    let (letters, endings) = match language {
        Language::Urdu => (urdu::PRACTICE_LETTERS, &urdu::PRACTICE_ENDINGS[..]),
        _ => (PRACTICE_LETTERS, &PRACTICE_ENDINGS[..]),
    };
    let length = 3 + chance.below(3);
    let mut word: Vec<char> = (0..length).map(|_| pick(chance, letters)).collect();
    word.extend(chance.choice(endings).chars());
    word
}

/// Read common words back and note for each what must be avoided, until every letter is there.
fn repair_words(hand: &mut Hand, reader: &Reader, font: &BaseFont, progress: &mut dyn FnMut(f64)) {
    struct Word { letters: Vec<char>, repair: Repair, best: Option<(f64, Repair)>, is_open: bool }
    let common_words = match hand.language { Language::Urdu => urdu::COMMON_WORDS, _ => COMMON_WORDS };
    let mut seen = HashSet::new();
    let mut all: Vec<Word> = words(common_words).into_iter().filter(|word| seen.insert(word.clone()))
        .map(|letters| Word { letters, repair: Repair::default(), best: None, is_open: true }).collect();
    for attempt in 1..=REPAIR_TRIES {
        let waiting: Vec<usize> = (0..all.len()).filter(|&i| all[i].is_open).collect();
        let lines = waiting.chunks(WORDS_PER_LINE);
        let count = lines.len();
        for (number, line) in lines.enumerate() {
            progress(((attempt - 1) as f64 + number as f64 / count as f64) / REPAIR_TRIES as f64);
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
                for (&sample, _) in drawing.samples.iter().zip(&certainty).filter(|(_, sure)| **sure <= LOST) {
                    word.repair.samples.push(sample);
                    if attempt == REPAIR_TRIES - 1 {
                        word.repair.letters.extend(&hand.samples[sample].letters); // the last try takes the base font
                    }
                }
            }
        }
    }
    for word in all {
        if let Some((_, repair)) = word.best.filter(|(_, repair)| !repair.samples.is_empty()) {
            hand.repairs.push((word.letters.into_iter().collect(), repair));
        }
    }
}

/// Put words on an empty line of usual height and enough width.
///
/// The reader was trained on whole lines and stretches short pictures, which would distort them.
fn as_line(ink: Grid<f32>, base: f64, line_height: f64) -> Grid<f32> {
    let up = ((0.6 * line_height - base) as i64).max(0) as usize;
    let down = ((line_height - (up + ink.height) as f64) as i64).max(0) as usize;
    let height = up + ink.height + down;
    let missing = ((2.8 * height as f64) as usize).saturating_sub(ink.width + 12);
    ink.padded(up, down, 6 + missing, 6)
}
