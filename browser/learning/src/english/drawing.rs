//! Write English words with a hand's samples: murmurink/handwriting/english/drawing.py once more, as far as learning needs it. The page
//! draws with web/engine/ink/ instead.
use super::samples::{Hand, LONGEST};
use crate::drawing::{Drawing, KEPT_PATHS, Placed, gap, join, joint_cost, left_of, paste, vary};
use crate::font::BaseFont;
use crate::numbers::{Random, crc32};
use crate::samples::{Repair, Sample};

const STUB: f64 = 0.7; // cost of a connecting stroke that meets no other
const STUB_ROOM: f64 = 0.6;
const LEAST_ROOM: f64 = 0.7; // between letters that are not joined, in pen widths

/// Draw a word, mirrored and without its slant. `practising` spreads the use evenly over all samples, so that the reader can test
/// each of them.
pub fn draw_word(hand: &mut Hand, font: &BaseFont, word: &[char], seed: usize, repair: &Repair, practising: bool) -> Drawing {
    let text: String = word.iter().collect();
    let mut chance = Random::new(crc32(format!("{text}|{seed}").as_bytes()));
    let samples = choose_samples(hand, font, word, &mut chance, repair, practising);
    let is_joined = |&before: &usize, &after: &usize| hand.samples[before].exit.is_some() && hand.samples[after].entry.is_some();
    let (mut placed, mut stub) = (Vec::<Placed>::new(), false);
    for group in samples.chunk_by(is_joined) {
        let some = |number: usize| &hand.samples[number];
        let (ink, base) = join(group.iter().map(|&s| some(s)), hand.stroke);
        let (ink, base) = vary(ink, base, &mut chance);
        let mut x = 0;
        if let Some(before) = placed.last() {
            // A connecting stroke that meets no other fills a part of the room.
            let share = if stub || some(group[0]).entry.is_some() { STUB_ROOM } else { 1.0 };
            let room = gap(&hand.letter_gaps, &mut chance).max(LEAST_ROOM * hand.stroke) * share;
            x = left_of(before, &ink, base, room, hand.stroke);
        }
        stub = some(group[group.len() - 1]).exit.is_some();
        placed.push(Placed { ink, x, base });
    }
    let (ink, base) = paste(&placed);
    Drawing { ink, base, samples }
}

/// Cheapest way to cover the word: few pieces, usual samples, connecting strokes that fit (dynamic programming).
fn choose_samples(hand: &mut Hand, font: &BaseFont, text: &[char], chance: &mut Random, repair: &Repair, practising: bool) -> Vec<usize> {
    #[derive(Clone, Copy)]
    struct Path { cost: f64, sample: Option<usize>, before: usize }
    let mut all = vec![Path { cost: 0.0, sample: None, before: 0 }];
    let mut ending: Vec<Vec<usize>> = vec![Vec::new(); text.len() + 1]; // the paths that end at each position
    ending[0].push(0);
    for start in 0..text.len() {
        for end in start + 1..=text.len().min(start + LONGEST) {
            for number in hand.options(&text[start..end], font) {
                let sample = &hand.samples[number];
                let mut own = 1.0 + sample.cost + chance.uniform(0.0, 0.7);
                if practising { // every sample has its turn
                    own += 1.5 * sample.tests.len() as f64;
                }
                if repair.samples.contains(&number) {
                    own += 5.0;
                }
                own += STUB * ((start == 0 && sample.entry.is_some()) as u8 + (end == text.len() && sample.exit.is_some()) as u8) as f64;
                let options = ending[start].iter().map(|&before| {
                    let left = all[before].sample.map(|s| &hand.samples[s]);
                    Path { cost: all[before].cost + own + meeting(left, sample, hand), sample: Some(number), before }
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
    let mut path = all[ending[text.len()][0]];
    while let Some(sample) = path.sample {
        chosen.push(sample);
        path = all[path.before];
    }
    chosen.reverse();
    chosen
}

/// How badly two neighbours fit.
fn meeting(before: Option<&Sample>, after: &Sample, hand: &Hand) -> f64 {
    let Some(before) = before else { return 0.0 };
    match (before.exit, after.entry) {
        (None, None) => 0.8 * hand.joined, // lifting the pen is unusual for somebody who joins letters
        (Some(_), Some(_)) => joint_cost(Some(before), after, hand.stroke),
        _ => STUB,
    }
}
