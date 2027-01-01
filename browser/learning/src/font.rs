//! Letters that the page does not have: a base font redrawn with the writer's pen width and letter size. The first half
//! of murmurink/handwriting/base_font.py ran in browser/learning/build.py, so neither the font nor HarfBuzz is needed here.
use crate::grid::Grid;
use crate::letters::Letter;
use crate::numbers::round;
use crate::vision::{disc, scale_to, shrink, thick_line, to_byte};
use std::collections::{HashMap, HashSet};

const LARGER: f64 = 4.0; // drawn larger first, so that shrinking makes the edge as soft as scanned ink

#[derive(Default)]
pub struct Shape {
    pub width: usize, // of the letter with its dots
    pub body: Option<[f64; 3]>, // width and height without dots, and how far it reaches below the baseline
    baseline: i64,
    bones: Vec<(i64, i64)>, // the centre line: rows and columns
}

pub struct BaseFont {
    shapes: HashMap<Letter, Shape>,
    missing: Shape,
}

impl BaseFont {
    /// Reads what build.py wrote. None if the file is damaged.
    pub fn new(data: &[i16]) -> Option<BaseFont> {
        let mut numbers = data.iter().map(|&v| v as i64);
        let mut shapes = HashMap::new();
        while let Some(first) = numbers.next() {
            let mut next = || numbers.next();
            let character = |code: i64| char::from_u32(code as u16 as u32);
            let (first, alef) = (character(first)?, next()?);
            let alef = if alef == 0 { None } else { Some(character(alef)?) };
            let letter = Letter { first, alef, joined_right: next()? == 1, joined_left: next()? == 1 };
            let (width, baseline) = (next()? as usize, next()?);
            let body = [next()? as f64, next()? as f64, next()? as f64];
            let count = next()?;
            let bones = (0..count).map(|_| Some((next()?, next()?))).collect::<Option<_>>()?;
            shapes.insert(letter, Shape { width, baseline, body: (body[0] > 0.0).then_some(body), bones });
        }
        Some(BaseFont { shapes, missing: Shape { width: 1, ..Shape::default() } })
    }

    pub fn shape(&self, letter: &Letter) -> &Shape {
        self.shapes.get(letter).unwrap_or(&self.missing)
    }

    /// The letter in the size and with the pen of a writer: its ink, and the row of its writing line.
    pub fn draw(&self, letter: &Letter, size: (f64, f64), stroke: f64) -> (Grid<u8>, f64) {
        let Shape { baseline, bones, .. } = self.shape(letter);
        redraw(bones, *baseline, size, stroke)
    }
}

/// Draws a centre line larger or smaller with a new pen: the ink, and the row of its writing line.
pub fn redraw(bones: &[(i64, i64)], baseline: i64, (wide, tall): (f64, f64), stroke: f64) -> (Grid<u8>, f64) {
    if bones.is_empty() {
        return (Grid::new(3, 3), 1.0);
    }
    let up = |row: i64| (baseline - row) as f64 * tall;
    let highest = bones.iter().map(|&(row, _)| up(row)).fold(f64::MIN, f64::max);
    let left = bones.iter().map(|&(_, column)| column).min().unwrap_or(0);
    let margin = stroke + 3.0;
    let place = |&(row, column): &(i64, i64)| ((column - left) as f64 * wide + margin, highest - up(row) + margin);
    let (right, low) = bones.iter().map(place).fold((0f64, 0f64), |(right, low), (x, y)| (right.max(x), low.max(y)));
    let mut big = Grid::new(((low + margin) * LARGER) as usize + 1, ((right + margin) * LARGER) as usize + 1);
    let known: HashSet<(i64, i64)> = bones.iter().copied().collect();
    let point = |bone: &(i64, i64)| {
        let (x, y) = place(bone);
        (round(x * LARGER), round(y * LARGER))
    };
    for bone in bones {
        for (down, along) in [(0, 1), (1, 0), (1, 1), (1, -1)] {
            let next = (bone.0 + down, bone.1 + along);
            if known.contains(&next) {
                thick_line(&mut big, point(bone), point(&next), round(stroke * LARGER).max(1));
            }
        }
        // A dot shrinks to one lonely pixel, which no line reaches.
        let around = (-1..2).flat_map(|down| (-1..2).map(move |along| (bone.0 + down, bone.1 + along)));
        if around.filter(|near| known.contains(near)).count() <= 1 {
            disc(&mut big, point(bone), ((stroke * 2.4) as i64).max(1));
        }
    }
    let size = (big.height / LARGER as usize, big.width / LARGER as usize);
    let small = shrink(&big, size.0, size.1, scale_to((big.height, big.width), size));
    (small.map(to_byte), highest + margin)
}
