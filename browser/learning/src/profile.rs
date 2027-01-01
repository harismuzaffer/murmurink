//! Writes a learned hand as murmurink/handwriting/imitation.py saves it: profile.json, and the ink that goes into ink.npz.
use crate::font::BaseFont;
use crate::letters::{Language, Letter};
use crate::samples::{Edge, Hand, Sample};
use std::fmt::Write;

const VERSION: u32 = 2; // of the saved form
const PREPARED: &str = "0123456789٠١٢٣٤٥٦٧٨٩.،؟!:؛()\"-";

pub struct Profile {
    pub text: String, // profile.json
    pub places: Vec<u32>, // for each picture: number of its sample, height, width
    pub ink: Vec<u8>, // the pictures one after the other
}

pub fn write(hand: &mut Hand, font: &BaseFont) -> Profile {
    for first in PREPARED.chars() {
        hand.options(&[Letter { first, alef: None, joined_right: false, joined_left: false }], font);
    }
    let order: Vec<usize> = hand.order.iter().flat_map(|key| hand.options[key].iter().copied()).collect();
    let mut number = vec![0; hand.samples.len()];
    order.iter().enumerate().for_each(|(i, &sample)| number[sample] = i);
    let (mut places, mut ink) = (Vec::new(), Vec::new());
    for (i, sample) in order.iter().map(|&s| &hand.samples[s]).enumerate().filter(|(_, sample)| !sample.from_font) {
        places.extend([i as u32, sample.ink.height as u32, sample.ink.width as u32]);
        ink.extend_from_slice(&sample.ink.data);
    }
    let samples = list(order.iter().map(|&s| sample(&hand.samples[s])));
    let repairs = hand.repairs.iter().map(|(word, repair)| {
        let samples = list(repair.samples.iter().map(|&s| number[s].to_string()));
        format!("{}: {{\"samples\": {samples}, \"letters\": {}}}", quoted(word), letters(&repair.letters))
    }).collect::<Vec<_>>().join(", ");
    let numbers = |some: &[f64]| list(some.iter().map(|v| format!("{v:?}")));
    let language = match hand.language {
        Language::Urdu => ", \"language\": \"ur\"",
        _ => "", // as before there were others
    };
    let mut text = String::new();
    let _ = write!(text, "{{\"version\": {VERSION}, \"stroke\": {:?}, \"line_height\": {:?}, \"darkness\": {:?}, \
        \"font_size\": {}, \"gaps\": {{\"letter\": {}, \"word\": {}}}, \"sway\": {:?}, \"samples\": {samples}, \
        \"repairs\": {{{repairs}}}{language}}}", hand.stroke, hand.line_height, hand.darkness,
        numbers(&[hand.font_size.0, hand.font_size.1]), numbers(&hand.letter_gaps.all), numbers(&hand.word_gaps.all), hand.sway);
    Profile { text, places, ink }
}

fn sample(s: &Sample) -> String {
    format!("{{\"letters\": {}, \"base\": {:?}, \"entry\": {}, \"exit\": {}, \"right_pad\": {}, \"left_pad\": {}, \
        \"cost\": {:?}, \"from_font\": {}}}", letters(&s.letters), s.base, edge(s.entry), edge(s.exit), s.right_pad,
        s.left_pad, s.cost, s.from_font)
}

pub fn edge(edge: Option<Edge>) -> String {
    edge.map_or("null".into(), |(top, bottom)| format!("[{top:?}, {bottom:?}]"))
}

fn letters(some: &[Letter]) -> String {
    list(some.iter().map(|one| format!("[{}, {}, {}]", quoted(&one.text()), one.joined_right, one.joined_left)))
}

pub fn list(some: impl Iterator<Item = String>) -> String {
    format!("[{}]", some.collect::<Vec<_>>().join(", "))
}

pub fn quoted(text: &str) -> String {
    let mut out = String::from("\"");
    for c in text.chars() {
        match c {
            '"' | '\\' => out.extend(['\\', c]),
            c if c < ' ' => { let _ = write!(out, "\\u{:04x}", c as u32); }
            c => out.push(c),
        }
    }
    out + "\""
}
