//! Name the written words: murmurink/handwriting/english/words.py once more. The reader's own spelling is corrected with a word list,
//! and doubtful words are left out.
use crate::numbers::sum;
use crate::reader::{Reader, Scores, best_path, highest};
use std::collections::HashSet;

const PUNCTUATION: &str = ".,;:!?'\"-()&";
const MOST_CHANGES: usize = 2; // letters by which the reading may differ from a word of the list
const MOST_OPTIONS: usize = 25; // words that are compared with the picture itself
const LARGEST_LOSS: f64 = 1.6; // how much less likely per letter the word may be than what the reader saw
const CLEAR_WINNER: f64 = 1.0; // the next word of the list must be this much less likely
const UNLISTED: f32 = 0.10; // doubt per letter up to which a word that is in no list, such as a name, is believed

/// A word of a line and the rows of the reader's scores that hold it.
pub struct Word {
    pub text: Vec<char>,
    pub first: usize,
    pub last: usize,
    pub sure: bool,
}

/// English words, and which of them a reading could mean.
pub struct WordList {
    words: Vec<Entry>,
    known: HashSet<String>, // in small letters
}

struct Entry {
    word: String,
    counts: [i8; 26], // how often it has each letter
}

impl WordList {
    /// Reads what browser/learning/build.py packed: each word as the number of letters that it shares with the start of the word
    /// before it, one digit, then its other letters.
    pub fn unpack(packed: &str) -> WordList {
        let mut words: Vec<Entry> = Vec::new();
        let mut word = String::new();
        let mut keep = |word: &str| if !word.is_empty() {
            words.push(Entry { word: word.into(), counts: count_letters(word) });
        };
        for c in packed.chars() {
            match c.to_digit(10) {
                Some(shared) => {
                    keep(&word);
                    word.truncate(shared as usize);
                }
                None => word.push(c),
            }
        }
        keep(&word);
        WordList { known: words.iter().map(|entry| entry.word.to_ascii_lowercase()).collect(), words }
    }

    /// The words of the list that differ least from a reading.
    fn near(&self, read: &str) -> Vec<&str> {
        let (counts, small) = (count_letters(read), read.to_ascii_lowercase());
        let mut near: Vec<(usize, &str)> = self.words.iter().filter(|entry| {
            // Two changed letters differ in at most four letter counts, which is quick to compare.
            let differences = entry.counts.iter().zip(&counts).map(|(a, b)| a.abs_diff(*b) as usize).sum::<usize>();
            entry.word.len().abs_diff(read.len()) <= MOST_CHANGES && differences <= 2 * MOST_CHANGES
        }).map(|Entry { word, .. }| (changed_letters(word.to_ascii_lowercase().as_bytes(), small.as_bytes()), word.as_str())).collect();
        near.retain(|(changes, _)| *changes <= MOST_CHANGES);
        near.sort_unstable();
        near.into_iter().map(|(_, word)| word).take(MOST_OPTIONS).collect()
    }

    /// Share of the letters that stand in words of the list. Words of one or two letters come about by chance.
    pub fn share_in(&self, texts: &[String]) -> f64 {
        let (mut known, mut all) = (0, 0);
        for word in texts.iter().flat_map(|text| text.split_whitespace()) {
            let word = word.trim_matches(is_punctuation).to_ascii_lowercase();
            all += word.len();
            if word.len() > 2 && self.known.contains(&word) {
                known += word.len();
            }
        }
        known as f64 / all.max(1) as f64
    }
}

fn is_punctuation(c: char) -> bool {
    PUNCTUATION.contains(c)
}

fn count_letters(word: &str) -> [i8; 26] {
    let mut counts = [0; 26];
    word.bytes().filter(u8::is_ascii_alphabetic).for_each(|c| counts[(c.to_ascii_lowercase() - b'a') as usize] += 1);
    counts
}

/// Fewest letters to add, drop or change.
fn changed_letters(first: &[u8], second: &[u8]) -> usize {
    let mut row: Vec<usize> = (0..=second.len()).collect();
    for (count, letter) in first.iter().enumerate() {
        let mut before = std::mem::replace(&mut row[0], count + 1);
        for (k, other) in second.iter().enumerate() {
            let change = before + (letter != other) as usize;
            before = row[k + 1];
            row[k + 1] = (before + 1).min(row[k] + 1).min(change);
        }
    }
    row[second.len()]
}

/// Every word of a line as well as it can be told.
pub fn name_words(reader: &Reader, words: &WordList, scores: &Scores) -> Vec<Word> {
    let rows: Vec<&[f32]> = scores.rows().collect();
    split_words(&rows, reader.characters(std::iter::once(' '))[0]).into_iter()
        .filter_map(|(first, last)| name_word(reader, words, &rows[first..=last], first, last)).collect()
}

fn name_word(reader: &Reader, words: &WordList, rows: &[&[f32]], first: usize, last: usize) -> Option<Word> {
    let read = reader.read(rows.iter().copied());
    let read = read.trim();
    if read.is_empty() {
        return None;
    }
    let word = |text: &str, sure| Some(Word { text: text.chars().collect(), first, last, sure });
    let best: Vec<f32> = rows.iter().map(|row| row[highest(row)]).collect();
    let core = read.trim_matches(is_punctuation);
    if !core.is_empty() && !core.contains(|c: char| c.is_ascii_digit()) {
        let (before, after) = read.split_once(core)?;
        let mut likely: Vec<(f64, String)> = Vec::new();
        for near in words.near(core) {
            let mut spellings = vec![near.to_owned()];
            if core.starts_with(|c: char| c.is_ascii_uppercase()) {
                spellings.push(near[..1].to_ascii_uppercase() + &near[1..].to_ascii_lowercase());
            }
            for spelling in spellings {
                let text = format!("{before}{spelling}{after}");
                if !likely.iter().any(|(_, known)| *known == text) {
                    likely.push((likelihood(rows, &reader.characters(text.chars())), text));
                }
            }
        }
        likely.sort_by(|a, b| b.0.total_cmp(&a.0));
        if let Some((most, text)) = likely.first().filter(|(most, text)| (sum(&best) as f64 - most) / (text.len() as f64) < LARGEST_LOSS) {
            let second = likely.get(1).map_or(f64::NEG_INFINITY, |(second, _)| *second);
            return word(text, most - second > CLEAR_WINNER);
        }
    }
    let letters: Vec<f32> = rows.iter().zip(best).filter(|(row, _)| highest(row) != 0).map(|(_, best)| best).collect();
    word(read, -(sum(&letters) / letters.len() as f32) < UNLISTED)
}

/// First and last row of each word, cut in the middle of the spaces that the reader saw.
fn split_words(rows: &[&[f32]], space: usize) -> Vec<(usize, usize)> {
    let best: Vec<usize> = rows.iter().map(|row| highest(row)).collect();
    let (mut cuts, mut start) = (vec![0], None);
    for row in 0..=best.len() {
        match (best.get(row) == Some(&space), start) {
            (true, None) => start = Some(row),
            (false, Some(from)) => {
                cuts.push((from + row) / 2);
                start = None;
            }
            _ => {}
        }
    }
    cuts.push(best.len());
    cuts.windows(2).filter(|cut| best[cut[0]..cut[1]].iter().any(|&letter| letter > 0 && letter != space))
        .map(|cut| (cut[0], cut[1] - 1)).collect()
}

/// Log-probability of the most likely way to read `ids` in these rows.
pub fn likelihood(rows: &[&[f32]], ids: &[usize]) -> f64 {
    if rows.len() < ids.len() { f64::NEG_INFINITY } else { sum(&best_path(rows, ids).1) as f64 }
}
