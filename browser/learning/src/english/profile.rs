//! Writes a learned English hand as murmurink/handwriting/english/profile.py saves it: profile.json, and the ink that goes into ink.npz.
use super::samples::Hand;
use crate::profile::{Profile, edge, list, quoted};
use crate::samples::Sample;

const VERSION: u32 = 1; // of the saved form of English hands

pub fn write(hand: &Hand) -> Profile {
    let order: Vec<usize> = hand.options.iter().flat_map(|(_, some)| some.iter().copied()).collect();
    let mut number = vec![None; hand.samples.len()];
    order.iter().enumerate().for_each(|(i, &sample)| number[sample] = Some(i));
    let (mut places, mut ink) = (Vec::new(), Vec::new());
    for (i, sample) in order.iter().map(|&s| &hand.samples[s]).enumerate() {
        places.extend([i as u32, sample.ink.height as u32, sample.ink.width as u32]);
        ink.extend_from_slice(&sample.ink.data);
    }
    let samples = list(order.iter().map(|&s| describe(&hand.samples[s])));
    // A repair may also avoid a letter of the base font, which is not saved and has no number.
    let repairs = hand.repairs.iter().map(|(word, repair)| {
        format!("{}: {}", quoted(word), list(repair.samples.iter().filter_map(|&s| number[s]).map(|i| i.to_string())))
    }).collect::<Vec<_>>().join(", ");
    let numbers = |some: &[f64]| list(some.iter().map(|v| format!("{v:?}")));
    let text = format!("{{\"version\": {VERSION}, \"language\": \"en\", \"stroke\": {:?}, \"line_height\": {:?}, \"darkness\": {:?}, \
        \"slant\": {:?}, \"x_height\": {:?}, \"joined\": {:?}, \"sway\": {:?}, \"gaps\": {{\"letter\": {}, \"word\": {}}}, \
        \"samples\": {samples}, \"repairs\": {{{repairs}}}}}", hand.stroke, hand.line_height, hand.darkness, hand.slant, hand.x_height,
        hand.joined, hand.sway, numbers(&hand.letter_gaps.all), numbers(&hand.word_gaps));
    Profile { text, places, ink }
}

fn describe(s: &Sample) -> String {
    let letters: String = s.letters.iter().map(|letter| letter.first).collect();
    format!("{{\"letters\": {}, \"base\": {:?}, \"entry\": {}, \"exit\": {}, \"right_pad\": {}, \"left_pad\": {}, \"cost\": {:?}}}",
        quoted(&letters), s.base, edge(s.entry), edge(s.exit), s.right_pad, s.left_pad, s.cost)
}
