//! Urdu letters that a page does not have, built from strokes of the same hand: murmurink/handwriting/urdu.py once more, where
//! the reasons for the numbers are.
use crate::cutting::Line;
use crate::drawing::join;
use crate::font::{BaseFont, redraw};
use crate::grid::Grid;
use crate::letters::{Kind, Language, Letter, Side, every_form};
use crate::numbers::round;
use crate::samples::{Edge, Hand, Mark, Sample, is_ink, with_mark};
use crate::vision::{resize_by_area, thick_line, thin, to_byte};
use std::collections::HashMap;

pub const PRACTICE_LETTERS: &str = "ابپتٹثجچحخدڈذرڑزسشصضطظعغفقکگلمنہویھ";
pub const PRACTICE_ENDINGS: [&str; 5] = ["", "", "ے", "ں", "ی"];
pub const PRACTICE_LINES: usize = 160;
pub const COMMON_WORDS: &str = include_str!("../../../murmurink/handwriting/common_words_urdu.txt");
const SMALL_TAH: f64 = 0.42; // of the size of a normal tah
const BUILT_COST: f64 = 0.8; // like a letter made from another letter's body
const KAF_BOWL: f64 = 0.55; // width of the bowl of a last kaf, of the width of a ba
const ENOUGH: usize = 2; // samples of the writer's own; then nothing is built
const MOST_BUILT: usize = 3;
const TOO_HIGH: f64 = 1.5; // times the usual height of a letter
const SURE: f64 = 0.9; // probability of a letter that was read without knowing the text
const REFUSED: f64 = 9.0; // cost of a cut that is not used
// The little comma under a joined he, by the size of its picture.
const HOOK: [(f64, f64); 6] = [(0.60, 0.20), (0.40, 0.28), (0.42, 0.45), (0.60, 0.50), (0.58, 0.68), (0.38, 0.84)];
const LARGER: usize = 4; // drawn larger first, so that shrinking makes a soft edge

/// Letters of a family, without their dots.
pub type Families = HashMap<Vec<Letter>, Vec<Sample>>;

/// Refuse cuts that left a letter much higher than it is, which is ink of its neighbour.
pub fn doubt_cuts(lines: &mut [Line], tall: f64, stroke: f64, font: &BaseFont) {
    for group in lines.iter_mut().flat_map(|line| &mut line.groups) {
        for k in 0..group.pieces.len() {
            let letter = group.pieces[k].letter;
            let after_round_kaf = k > 0 && group.pieces[k - 1].letter.is("کگ")
                && (letter.is("ال") || letter.first == 'ل' && letter.alef == Some('ا'));
            if after_round_kaf {
                refuse_right(&mut group.pieces, k);
                continue;
            }
            let shape = if letter.is_arabic() { font.shape(&letter).body } else { None };
            let (Some([_, height, _]), Some([top, bottom, _, _])) = (shape, group.owner.bounds(k)) else { continue };
            if ((bottom - 1 - top) as f64) < TOO_HIGH * height * tall + stroke {
                continue;
            }
            if letter.joined_right {
                refuse_right(&mut group.pieces, k);
            }
            if letter.joined_left {
                refuse_right(&mut group.pieces, k + 1);
            }
        }
    }
}

/// Refuse the cut between a letter and the one before it.
fn refuse_right(pieces: &mut [crate::cutting::Piece], k: usize) {
    pieces[k].right_cost = REFUSED;
    pieces[k - 1].left_cost = REFUSED;
}

/// Refuse letters whose name the reader guessed and is not sure of, as they would be drawn for the wrong letter.
pub fn doubt_names(lines: &mut [Line]) {
    for line in lines.iter_mut().filter(|line| line.text_is_guessed) {
        for piece in line.groups.iter_mut().flat_map(|group| &mut group.pieces) {
            piece.misnamed |= piece.certainty < SURE.ln();
        }
    }
}

/// The Urdu letter that is written with the same ink, or None. Dots of a last ya and the small kaf inside ك are not Urdu.
fn from_arabic(letter: &Letter) -> Option<Letter> {
    let first = match (letter.first, letter.joined_left) {
        ('ك', true) => 'ک',
        ('ي', true) => 'ی',
        ('ك' | 'ي', false) | ('إ' | 'ٱ', _) => return None,
        ('ه', true) => 'ھ',
        ('ه', false) => 'ہ',
        ('ى', _) => 'ی',
        ('ة', _) => 'ۃ',
        (other, _) => other,
    };
    if matches!(letter.alef, Some('إ' | 'ٱ')) { None } else { Some(Letter { first, ..*letter }) }
}

/// The samples of an Arabic page that can stand in Urdu text, with their Urdu names.
pub fn as_urdu(samples: Vec<(Vec<Letter>, Vec<Sample>)>) -> Vec<(Vec<Letter>, Vec<Sample>)> {
    samples.into_iter().filter_map(|(letters, mut some)| {
        let letters = letters.iter().map(from_arabic).collect::<Option<Vec<Letter>>>()?;
        some.iter_mut().for_each(|sample| sample.letters.clone_from(&letters));
        Some((letters, some))
    }).collect()
}

/// Build the letters of which the page has too few samples. The base font stays the last resort for each of them.
pub fn add_built(hand: &mut Hand, families: &Families, marks: &[(Kind, Vec<Mark>)], font: &BaseFont) {
    let forms = every_form(Language::Urdu);
    let stroke = hand.stroke;
    let letter = |first, joined_right, joined_left| Letter { first, alef: None, joined_right, joined_left };
    let bodies = |first, right, left| {
        let mut some = families.get(&vec![letter(first, right, left)]).cloned().unwrap_or_default();
        some.truncate(MOST_BUILT); // the best ones come first
        some
    };
    let found = |wanted: Kind| marks.iter().find(|(kind, _)| *kind == wanted).map(|(_, some)| some.clone());
    let printed_tah = hand.font_sample(letter('ط', false, false), font);
    // Offer built samples beside what the page itself gave.
    let mut put = |letter: Letter, built: Vec<Sample>| {
        let own = hand.options.get(&vec![letter]).map_or(0, Vec::len);
        if own < ENOUGH && forms.contains(&letter) { // ڈ, for example, never joins the letter after it
            for sample in built {
                hand.add(&[letter], Sample { cost: sample.cost + BUILT_COST, tests: Vec::new(), ..sample });
            }
        }
    };
    const EVERYWHERE: [(bool, bool); 4] = [(false, false), (true, false), (false, true), (true, true)];
    let tahs = found(Kind::Tah).unwrap_or_else(|| {
        let own = EVERYWHERE[..3].iter().find_map(|&(right, left)| bodies('ط', right, left).into_iter().next());
        vec![small_tah(&own.unwrap_or(printed_tah), stroke)]
    });
    for (first, body) in [('ٹ', 'ب'), ('ڈ', 'د'), ('ڑ', 'ر')] {
        for (right, left) in EVERYWHERE {
            let letter = letter(first, right, left);
            put(letter, bodies(body, right, left).iter().filter_map(|own| with_mark(own, letter, &tahs, stroke)).collect());
        }
    }
    let hooks = found(Kind::Hook)
        .unwrap_or_else(|| vec![Mark { ink: hook_ink(stroke), gap: 0.8 * stroke, shift: 0.0, side: Side::Below }]);
    for right in [false, true] {
        let he = letter('ہ', right, true);
        put(he, bodies('ب', right, true).iter().filter_map(|tooth| with_mark(tooth, he, &hooks, stroke)).collect());
        let starts = bodies('ک', right, true);
        let mut whole = bodies('ک', right, false);
        if whole.is_empty() {
            let ends = bodies('ب', true, false);
            whole = starts.iter().zip(&ends).map(|(start, end)| open_kaf(start, end, letter('ک', right, false), stroke)).collect();
        }
        put(letter('ک', right, false), whole.clone());
        for (left, kafs) in [(true, &starts), (false, &whole)] {
            let gaf = letter('گ', right, left);
            put(gaf, kafs.iter().filter_map(|kaf| second_bar(kaf, gaf, stroke)).collect());
        }
        for left in [false, true] { // it looks the same wherever it stands
            let he = letter('ھ', right, left);
            put(he, bodies('ھ', false, true).into_iter().map(|own| two_eyed(own, he, stroke)).collect());
        }
    }
}

/// The writer's own tah, made small but drawn with the full pen.
fn small_tah(tah: &Sample, stroke: f64) -> Mark {
    let bones = thin(&tah.ink.map(|v| is_ink(v) as u8));
    let (ink, _) = redraw(&bones, tah.base as i64, (SMALL_TAH, SMALL_TAH), 0.85 * stroke);
    Mark { ink, gap: 0.7 * stroke, shift: 0.0, side: Side::Above }
}

/// The little comma under a joined he.
fn hook_ink(stroke: f64) -> Grid<u8> {
    let size = round(4.0 * stroke).max(8) as usize;
    let mut big = Grid::<u8>::new(size * LARGER, size * LARGER);
    let points = HOOK.map(|(x, y)| [x, y].map(|share| (share * size as f64 * LARGER as f64) as i64));
    for pair in points.windows(2) {
        thick_line(&mut big, pair[0].into(), pair[1].into(), round(3.4 * stroke).max(1));
    }
    resize_by_area(&big.map(|v| v as f32), size, size).map(to_byte)
}

/// The he with two eyes from the start of a group, which may now also stand after a letter or at the end.
fn two_eyed(own: Sample, letter: Letter, stroke: f64) -> Sample {
    let entry = letter.joined_right.then_some((own.base - stroke, own.base));
    Sample { letters: vec![letter], entry, exit: own.exit.filter(|_| letter.joined_left), ..own }
}

/// Urdu writes the last kaf like the first, with a bowl after it. A whole ba would be too wide and read as a ya.
fn open_kaf(start: &Sample, end: &Sample, letter: Letter, stroke: f64) -> Sample {
    let narrower = |columns: usize| round(columns as f64 * KAF_BOWL) as usize;
    let ink = resize_by_area(&end.ink.map(|v| v as f32), end.ink.height, narrower(end.ink.width).max(3)).map(to_byte);
    let end = Sample { ink, right_pad: narrower(end.right_pad), left_pad: narrower(end.left_pad), ..end.clone() };
    let (ink, base) = join([start, &end].into_iter(), stroke);
    let down = base - round(start.base) as f64; // how far the first kaf moved
    let entry = start.entry.map(|(top, bottom)| (top + down, bottom + down));
    Sample {
        letters: vec![letter], ink: ink.map(|v| to_byte(v * 255.0)), base, entry, exit: None, right_pad: start.right_pad, left_pad: 0,
        cost: (start.cost + end.cost) / 2.0, from_font: false, tests: Vec::new(),
    }
}

/// Copy the upper end of the kaf's arm a little above it: that is the bar which makes a gaf.
fn second_bar(kaf: &Sample, letter: Letter, stroke: f64) -> Option<Sample> {
    let [top, bottom, _, _] = kaf.ink.bounds(is_ink)?;
    let arm = kaf.ink.part(top, (top + ((0.38 * (bottom - 1 - top) as f64) as usize).max(3)).min(kaf.ink.height), 0, kaf.ink.width);
    let up = round(2.4 * stroke) as usize;
    let room = up.saturating_sub(top);
    let mut ink = kaf.ink.padded(room, 0, 0, 0);
    for (row, bar) in arm.rows().enumerate() {
        ink.row_mut(top + room - up + row).iter_mut().zip(bar).for_each(|(v, &bar)| *v = bar.max(*v));
    }
    let moved = |edge: Option<Edge>| edge.map(|(top, bottom)| (top + room as f64, bottom + room as f64));
    let (entry, exit, base) = (moved(kaf.entry), moved(kaf.exit), kaf.base + room as f64);
    Some(Sample { letters: vec![letter], ink, base, entry, exit, ..kaf.clone() })
}
