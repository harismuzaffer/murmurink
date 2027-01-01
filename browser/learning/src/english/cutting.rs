//! Cut the words of a line into letters, joined or not: murmurink/handwriting/english/cutting.py once more.
use super::pages::{Place, WrittenLine};
use crate::cutting::INK;
use crate::grid::{Grid, Sparse};
use crate::numbers::median;
use crate::vision::{Piece, largest, pieces, runs_in};

const DOTTED: &str = "ij";
const IN_PARTS: &str = "ij!?:;\""; // what is written with a dot or in two equal strokes
const TALLEST_JOINT: f64 = 2.6; // in pen widths; a taller crossing means that a letter itself was cut
const SMALL_PIECE: f64 = 0.3; // a loose piece up to this share of its letter is not a part of it
const DOT: f64 = 3.0; // longest side of dirt or of a full stop, in pen widths

/// Where a cut goes through ink that connects two letters.
#[derive(Clone, Copy)]
pub struct Joint {
    pub column: i64,
    pub top: i64,
    pub bottom: i64,
}

/// `owner` has the size of the line's picture from column `left` on: 1 + index of the letter, 0 for paper.
pub struct CutWord {
    pub text: Vec<char>,
    pub sure: bool,
    pub places: Vec<Place>,
    pub left: usize,
    pub owner: Sparse<u8>,
    pub boxes: Vec<Option<[usize; 4]>>, // top, bottom, left and right of each letter in `owner`; None if it got no ink
    pub has_dot: Vec<bool>, // whether one part of a letter stands above another; only asked of i and j
    pub joints: Vec<Option<Joint>>, // between each two letters; None where the pen was lifted
    pub clean: Vec<bool>, // whether that cut is usable: at most one thin stroke
}

pub fn is_dotted(letter: char) -> bool {
    DOTTED.contains(letter)
}

/// Cut a line into words and each word into letters.
pub fn cut_line(line: WrittenLine, stroke: f64) -> (Grid<f32>, Vec<CutWord>) {
    let ink = line.ink.unpack();
    let places: Vec<&Place> = line.words.iter().flat_map(|word| &word.places).collect();
    if places.is_empty() {
        return (ink, Vec::new());
    }
    let seams: Vec<Vec<usize>> = places.windows(2).map(|pair| seam(&ink, pair[0], pair[1], stroke)).collect();
    let mut region = Grid::<i32>::new(ink.height, ink.width);
    for y in 0..ink.height {
        let row = region.row_mut(y);
        for path in &seams {
            row[path[y]] += 1;
        }
        (1..row.len()).for_each(|x| row[x] += row[x - 1]);
    }
    let letters: Vec<char> = places.iter().map(|place| place.letter).collect();
    let solid = ink.map(|v| v > INK);
    keep_whole(&mut region, &solid, &letters, stroke);
    let mut owner = region;
    owner.data.iter_mut().zip(&solid.data).for_each(|(owner, &solid)| *owner = if solid { *owner + 1 } else { 0 });
    tidy(&mut owner, &letters, stroke);
    let joints: Vec<(Option<Joint>, bool)> = seams.iter().enumerate().map(|(k, path)| joint_at_seam(&owner, path, k as i32 + 1, stroke)).collect();
    let (mut result, mut start) = (Vec::new(), 0);
    for word in line.words {
        let end = start + word.places.len();
        let own = |v: i32| v > start as i32 && v <= end as i32;
        if let Some([_, _, left, right]) = owner.bounds(own) {
            let window = owner.part(0, owner.height, left, right).map(|v| if own(v) { (v - start as i32) as u8 } else { 0 });
            let between = &joints[start..end - 1];
            result.push(CutWord {
                boxes: (1..=word.places.len()).map(|k| window.bounds(|v| v as usize == k)).collect(),
                has_dot: word.places.iter().enumerate().map(|(k, place)| is_dotted(place.letter) && has_dot(&window, k as u8 + 1)).collect(),
                text: word.text, sure: word.sure, places: word.places, left, owner: Sparse::pack(&window),
                joints: between.iter().map(|(joint, _)| joint.map(|joint| Joint { column: joint.column - left as i64, ..joint })).collect(),
                clean: between.iter().map(|(_, clean)| *clean).collect(),
            });
        }
        start = end;
    }
    (ink, result)
}

/// The path from top to bottom between two letters that crosses as little ink as possible: a column per row.
fn seam(ink: &Grid<f32>, a: &Place, b: &Place, stroke: f64) -> Vec<usize> {
    let apart = b.centre - a.centre;
    let reach = (0.15 * apart).max(0.0);
    let low = (a.centre + reach - stroke).max(0.0).min(ink.width as f64 - 3.0).max(0.0) as usize;
    let high = (b.centre - reach + stroke).max((low + 3) as f64).min(ink.width as f64) as usize;
    let middle = (a.centre + b.centre) / 2.0 - low as f64;
    // Ink costs most; without ink the path stays near the middle, and it dislikes to run aside.
    let aside: Vec<f64> = (0..high - low).map(|x| {
        let away = (x as f64 - middle).abs() / apart.max(1.0);
        0.02 + 0.12 * (away * away)
    }).collect();
    let cost = |y: usize, x: usize| (3.0 * ink[(y, low + x)]) as f64 + aside[x];
    let count = high - low;
    let mut total: Vec<f64> = (0..count).map(|x| cost(0, x)).collect();
    let mut back = Grid::<i8>::new(ink.height, count);
    let mut next = total.clone();
    for y in 1..ink.height {
        for x in 0..count {
            let left = if x > 0 { total[x - 1] + 0.03 } else { f64::INFINITY };
            let right = if x + 1 < count { total[x + 1] + 0.03 } else { f64::INFINITY };
            let best = left.min(total[x]).min(right);
            back[(y, x)] = if left == best { -1 } else if total[x] == best { 0 } else { 1 };
            next[x] = best + cost(y, x);
        }
        std::mem::swap(&mut total, &mut next);
    }
    let mut column = (0..count).min_by(|&a, &b| total[a].total_cmp(&total[b])).unwrap_or(0);
    let mut path = vec![0; ink.height];
    for y in (0..ink.height).rev() {
        path[y] = column + low;
        if y > 0 {
            column = (column as i64 + back[(y, column)] as i64) as usize;
        }
    }
    path
}

/// Give a stroke that a seam only grazes to one letter, and a dot to the nearest i or j.
fn keep_whole(region: &mut Grid<i32>, solid: &Grid<bool>, letters: &[char], stroke: f64) {
    let (labels, stats) = pieces(solid, |v| v, true);
    let (many, width) = (letters.len(), region.width);
    let mut votes = Grid::<i32>::new(stats.len(), many); // stroke, letter: pixels
    let mut columns = Grid::<i32>::new(many, width); // letter, column: pixels
    let mut rows = vec![0; region.height];
    for (at, &label) in labels.data.iter().enumerate().filter(|(_, label)| **label > 0) {
        let letter = region.data[at] as usize;
        votes[(label as usize, letter)] += 1;
        columns[(letter, at % width)] += 1;
        rows[at / width] += 1;
    }
    let totals: Vec<f64> = (0..many).map(|k| columns.row(k).iter().sum::<i32>() as f64).collect();
    let middle_row = middle_of(&rows).unwrap_or(0.0);
    let mut home: Vec<Option<i32>> = vec![None; stats.len()]; // the letter that the whole stroke goes to instead
    for label in 1..stats.len() {
        let (own, [x, y, wide, high, area]) = (votes.row(label), stats[label]);
        if (wide.max(high) as f64) < 4.0 * stroke && ((y + high) as f64) < middle_row { // perhaps the dot of an i
            let away = |k: usize| (middle_of(columns.row(k)).unwrap_or(-1e9) - (x as f64 + wide as f64 / 2.0)).abs();
            let mut nearest: Option<(usize, f64)> = None;
            for some in (0..many).filter(|&k| own[k] > 0) {
                for k in (some.saturating_sub(1)..many.min(some + 2)).filter(|&k| is_dotted(letters[k])) {
                    if nearest.is_none_or(|(_, best)| away(k) < best) {
                        nearest = Some((k, away(k)));
                    }
                }
            }
            if let Some((k, _)) = nearest {
                home[label] = Some(k as i32);
                continue;
            }
        }
        let most = (0..many).rev().max_by_key(|&k| own[k]).unwrap_or(0);
        // Not if another letter would lose most of itself.
        let spares = |k: usize| k == most || own[k] == 0 || (own[k] as f64) < 0.35 * totals[k];
        if own[most] < area && own[most] as f64 > 0.75 * area as f64 && (0..many).all(spares) {
            home[label] = Some(most as i32);
        }
    }
    for (region, &label) in region.data.iter_mut().zip(&labels.data) {
        if let Some(letter) = home[label as usize] {
            *region = letter;
        }
    }
}

/// The median place, if so many are at each place.
fn middle_of(counts: &[i32]) -> Option<f64> {
    let all: i32 = counts.iter().sum();
    let nth = |n: i32| {
        let mut before = 0;
        counts.iter().position(|count| { before += count; before > n }).map(|place| place as f64)
    };
    Some((nth((all - 1) / 2)? + nth(all / 2)?) / 2.0).filter(|_| all > 0)
}

/// Remove what does not belong to a letter: a piece that a seam cut off its neighbour goes back there, and dirt or the tail of
/// a letter on the line above goes away. All of them would be drawn again in every word.
fn tidy(owner: &mut Grid<i32>, letters: &[char], stroke: f64) {
    // Where each letter is; a letter only grows until its turn has come.
    let mut areas: Vec<Option<[usize; 4]>> = vec![None; letters.len() + 1];
    let grow = |area: &mut Option<[usize; 4]>, y: usize, x: usize| {
        let [top, bottom, left, right] = area.unwrap_or([y, y, x, x]);
        *area = Some([top.min(y), bottom.max(y), left.min(x), right.max(x)]);
    };
    for y in 0..owner.height {
        for (x, &number) in owner.row(y).iter().enumerate().filter(|(_, number)| **number > 0) {
            grow(&mut areas[number as usize], y, x);
        }
    }
    for (k, &letter) in letters.iter().enumerate() {
        let number = k as i32 + 1;
        let Some([top, bottom, left, right]) = areas[k + 1] else { continue };
        let window = owner.part(top / 2 * 2, bottom + 1, left.saturating_sub(1), right + 1); // the pieces are counted in pairs of rows
        let (labels, stats) = pieces(&window, |v| v == number, true);
        let Some(main) = largest(&stats).filter(|_| stats.len() > 2) else { continue };
        for (label, &[x, y, wide, high, area]) in stats.iter().enumerate().skip(1) {
            if label == main || area as f64 > SMALL_PIECE * stats[main][4] as f64 {
                continue;
            }
            let place = |y: i32, x: i32| (y as usize + top / 2 * 2, x as usize + left.saturating_sub(1));
            let own: Vec<(usize, usize)> = (y..y + high).flat_map(|y| (x..x + wide).map(move |x| (y, x)))
                .filter(|&(y, x)| labels[(y as usize, x as usize)] == label as i32).map(|(y, x)| place(y, x)).collect();
            // Every pixel around the piece counts once.
            let mut mark = Grid::<u8>::new(high as usize + 2, wide as usize + 2);
            let (first_row, first_column) = place(y, x);
            for &(y, x) in &own {
                (0..3).for_each(|down| (0..3).for_each(|along| mark[(y - first_row + down, x - first_column + along)] = 1));
            }
            let mut near = vec![0; letters.len() + 1];
            for (at, _) in mark.data.iter().enumerate().filter(|(_, mark)| **mark > 0) {
                let (y, x) = ((first_row + at / mark.width).wrapping_sub(1), (first_column + at % mark.width).wrapping_sub(1));
                // The window ends one column beside the letter.
                if y < owner.height && x + 1 >= left && x <= right + 1 && x < owner.width {
                    let other = owner[(y, x)];
                    near[other as usize] += (other > 0 && other != number) as i32;
                }
            }
            let most = (0..near.len()).rev().max_by_key(|&other| near[other]).unwrap_or(0);
            if near[most] > 0 {
                own.iter().for_each(|&(y, x)| {
                    owner[(y, x)] = most as i32;
                    grow(&mut areas[most], y, x);
                });
            } else if !IN_PARTS.contains(letter) && ((wide.max(high) as f64) < DOT * stroke || is_apart(&stats, main, label)
                                                     || letter.is_alphabetic() && is_beside(&stats, main, label)) {
                own.iter().for_each(|&place| owner[place] = 0);
            }
        }
    }
}

/// Whether a loose stroke is wholly above or below its letter, with much paper in between.
fn is_apart(stats: &[Piece], main: usize, label: usize) -> bool {
    let ([_, top, _, high, _], [_, y, _, own_high, _]) = (stats[main], stats[label]);
    (top - (y + own_high)).max(y - (top + high)) as f64 > 0.5 * high as f64
}

/// Whether a short loose stroke is wholly to the left or right of its letter: a comma, or the start of the next one.
fn is_beside(stats: &[Piece], main: usize, label: usize) -> bool {
    let ([left, _, wide, high, _], [x, _, own_wide, own_high, _]) = (stats[main], stats[label]);
    (own_high as f64) < 0.5 * high as f64 && (x >= left + wide || x + own_wide <= left)
}

/// The connecting stroke between two letters, and whether the cut through it is usable.
fn joint_at_seam(owner: &Grid<i32>, path: &[usize], left_letter: i32, stroke: f64) -> (Option<Joint>, bool) {
    let touches: Vec<u8> = path.iter().enumerate().map(|(y, &x)| {
        // The path moves aside by one column at most, so the neighbours of a cut are at most two columns away.
        (x > 0 && x < owner.width && (0..2).any(|shift| {
            let (before, after) = ((x - 1).saturating_sub(shift), (x + shift).min(owner.width - 1));
            owner[(y, before)] == left_letter && owner[(y, after)] == left_letter + 1
        })) as u8
    }).collect();
    let runs = runs_in(&touches);
    let Some(&(top, bottom)) = runs.iter().rev().max_by_key(|(top, bottom)| bottom - top) else { return (None, true) };
    let columns: Vec<f64> = path[top..bottom].iter().map(|&x| x as f64).collect();
    let joint = Joint { column: median(&columns) as i64, top: top as i64, bottom: bottom as i64 };
    (Some(joint), runs.len() == 1 && (bottom - top) as f64 <= TALLEST_JOINT * stroke)
}

/// Whether one part of a letter stands above another.
fn has_dot(owner: &Grid<u8>, number: u8) -> bool {
    let (_, stats) = pieces(owner, |v| v == number, true);
    let lowest = (1..stats.len()).rev().max_by_key(|&k| stats[k][1] + stats[k][3]).unwrap_or(0);
    let [_, top, _, high, _] = stats[lowest];
    (1..stats.len()).any(|k| k != lowest && (stats[k][1] + stats[k][3]) as f64 <= top as f64 + 0.35 * high as f64)
}
