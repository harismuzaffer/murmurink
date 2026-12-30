//! Cut a written line, whose text is known, into the ink of its single letters: khatt/handwriting/cutting.py once more.
use crate::font::BaseFont;
use crate::grid::{Grid, Sparse};
use crate::letters::{Kind, Language, Letter, Side, is_letter_or_number, order_on_paper, split_groups};
use crate::numbers::{fitted_curve, interpolate};
use crate::reader::Found;
use crate::vision::{Piece as Stroke, average_across, blur, narrow_side, pieces, runs_in};

pub const INK: f32 = 0.35; // ink level that counts as "the pen touched here"
const MARK_ABOVE: f64 = 3.2; // how far from the writing line dots can be, in letter widths
const MARK_BELOW: f64 = 1.6;
const MAX_DOT: f64 = 3.0; // longest side of a dot in pen widths; harakat are longer
const LOOSE_STROKES: &str = "كطظکگ"; // letters whose upper stroke is often not connected to the rest

/// One letter on the page. `right` and `left` are the columns where it was cut.
#[derive(Clone)]
pub struct Piece {
    pub letter: Letter,
    pub centre: f64, // where the reader saw it
    pub certainty: f64,
    pub right: i64,
    pub left: i64,
    pub right_cost: f64, // how unclean the cut is
    pub left_cost: f64,
    pub marks: Vec<usize>, // labels of its dots or hamza
    pub misnamed: bool, // probably not this letter, so not to be learned
}

/// Letters written in one connected stroke.
#[derive(Clone)]
pub struct Group {
    pub pieces: Vec<Piece>,
    pub word: usize,
    pub labels: Vec<usize>, // labels of its strokes; empty if it was not found
    pub owner: Owner,
}

/// For each pixel around the letters: 1 + index of the piece it belongs to.
#[derive(Clone, Default)]
pub struct Owner {
    pub top: usize,
    pub left: usize,
    pub grid: Grid<u8>,
}

impl Owner {
    pub fn at(&self, y: usize, x: usize) -> u8 {
        let (y, x) = (y.wrapping_sub(self.top), x.wrapping_sub(self.left));
        if y < self.grid.height && x < self.grid.width { self.grid[(y, x)] } else { 0 }
    }

    /// Top, bottom, left and right of a piece on the line; the ends are exclusive.
    pub fn bounds(&self, piece: usize) -> Option<[usize; 4]> {
        let [top, bottom, left, right] = self.grid.bounds(|v| v as usize == piece + 1)?;
        Some([top + self.top, bottom + self.top, left + self.left, right + self.left])
    }

    /// Give a whole stroke to a piece.
    fn add(&mut self, labels: &Grid<i32>, stats: &[Stroke], stroke: usize, piece: usize) {
        let [x, y, width, height, _] = stats[stroke].map(|v| v as usize);
        let (bottom, right) = (self.top + self.grid.height, self.left + self.grid.width);
        let (top, left) = (self.top.min(y), self.left.min(x));
        let (bottom, right) = (bottom.max(y + height), right.max(x + width));
        self.grid = self.grid.padded(self.top - top, bottom - self.top - self.grid.height,
                                     self.left - left, right - self.left - self.grid.width);
        (self.top, self.left) = (top, left);
        for row in y..y + height {
            for column in x..x + width {
                if labels[(row, column)] == stroke as i32 {
                    self.grid[(row - top, column - left)] = piece as u8 + 1;
                }
            }
        }
    }
}

/// The ink of a line and the number of the stroke that each pixel belongs to.
pub struct Pictures {
    pub ink: Grid<f32>,
    pub labels: Grid<i32>,
}

/// A line of writing taken apart. Its pictures are packed, because the lines of all pages are in memory together.
pub struct Line {
    ink: Sparse<u8>,
    labels: Sparse<i32>,
    pub stats: Vec<Stroke>,
    pub baseline: Vec<f64>, // row of the writing line, per column
    pub stroke: f64, // pen width
    pub groups: Vec<Group>,
    pub text_is_guessed: bool, // read by the reader, which makes mistakes
}

/// The part of a line around a group, and the group as it lies there.
pub struct Part {
    pub pictures: Pictures,
    pub group: Group,
    pub baseline: Vec<f64>,
    pub stroke: f64,
}

impl Line {
    pub fn unpacked(&self) -> Pictures {
        Pictures { ink: self.ink.unpack().map(|v| v as f32 / 255.0), labels: self.labels.unpack() }
    }

    /// Whole lines are slow to search, so the letters of a group are taken from its part of the line.
    pub fn around(&self, pictures: &Pictures, group: &Group) -> Part {
        const ROOM: usize = 8;
        let strokes = || group.labels.iter().chain(group.pieces.iter().flat_map(|p| &p.marks)).map(|&c| self.stats[c].map(|v| v as usize));
        let low = |side: usize| strokes().map(|s| s[side]).min().unwrap_or(0).saturating_sub(ROOM);
        let high = |side: usize, end: usize| (strokes().map(|s| s[side] + s[side + 2]).max().unwrap_or(0) + ROOM).min(end);
        let (left, top) = (low(0), low(1));
        let (right, bottom) = (high(0, pictures.ink.width), high(1, pictures.ink.height));
        let mut group = group.clone();
        for piece in &mut group.pieces {
            piece.left -= left as i64;
            piece.right -= left as i64;
        }
        group.owner.top -= top;
        group.owner.left -= left;
        Part {
            pictures: Pictures { ink: pictures.ink.part(top, bottom, left, right), labels: pictures.labels.part(top, bottom, left, right) },
            group,
            baseline: self.baseline[left..right].iter().map(|row| row - top as f64).collect(),
            stroke: self.stroke,
        }
    }

    pub fn baseline_at(&self, x: f64) -> f64 {
        row_at(&self.baseline, x)
    }
}

/// Row of the writing line at a column.
pub fn row_at(baseline: &[f64], x: f64) -> f64 {
    baseline[x.clamp(0.0, (baseline.len() - 1) as f64) as usize]
}

/// What is known about the text of a line.
#[derive(Clone, Copy)]
pub struct Hints {
    pub language: Language,
    pub vowel_marks: bool, // it has harakat, which are not in the text and must not be learned
    pub text_is_guessed: bool, // read by the reader, which makes mistakes
}

/// Match the strokes of a line with its letters, and cut connected letters apart.
pub fn cut_line(ink: Grid<f32>, text: &[char], found: &[Found], stroke: f64, font: &BaseFont, Hints { language, vowel_marks, text_is_guessed }: Hints) -> Line {
    let (labels, stats) = pieces(&ink, |v| v > INK, true);
    // Dirt far from the writing must not make the letters seem wider.
    let (left, right) = found.iter().fold((f64::MAX, f64::MIN), |(left, right), f| (left.min(f.left), right.max(f.right)));
    let width = (ink.width as f64).min(1.15 * (right - left));
    let spaces = text.iter().filter(|&&c| c == ' ').count();
    let pitch = width / ((text.len() - spaces) as f64 + 0.7 * (spaces + 1) as f64).max(1.0);
    let baseline = find_baseline(&ink, pitch);
    let mut cutter = Cutter { labels, stats, baseline, pitch, stroke, groups: groups_on_paper(text, found, language), font };
    // Thin pens draw dots as dashes that are wide compared with the stroke.
    let pen = stroke.max(0.12 * pitch);
    let (speck, mut small) = cutter.small_strokes(&ink, pen);
    if vowel_marks {
        cutter.add_floating_strokes(&mut small, pen);
    }
    cutter.match_strokes(&mut small);
    if language == Language::Urdu {
        cutter.release_arms(&mut small);
    }
    cutter.leave_out_neighbours();
    cutter.release_loose_strokes(&mut small, vowel_marks);
    let dots: Vec<usize> = (0..small.len()).filter(|&c| small[c] && !speck[c]).collect();
    let dot_size = vowel_marks.then_some(MAX_DOT * pen);
    for number in 0..cutter.groups.len() {
        if !cutter.groups[number].labels.is_empty() {
            cutter.cut_group(number);
        }
    }
    cutter.give_marks(&dots, pen, dot_size);
    match language {
        Language::Arabic => cutter.attach_upper_strokes(&small, vowel_marks),
        Language::Urdu => cutter.attach_arms(),
    }
    let Cutter { labels, stats, baseline, mut groups, .. } = cutter;
    groups.retain(|group| !group.labels.is_empty());
    let ink = Sparse::pack(&ink.map(|v| crate::vision::to_byte(v * 255.0)));
    Line { ink, labels: Sparse::pack(&labels), stats, baseline, stroke, groups, text_is_guessed }
}

/// The connected groups of the text, from the right edge of the paper to the left.
fn groups_on_paper(text: &[char], found: &[Found], language: Language) -> Vec<Group> {
    let (mut groups, mut start) = (Vec::new(), 0);
    for (number, word) in text.split(|&c| c == ' ').enumerate() {
        let mut rank = vec![0; word.len()];
        order_on_paper(word).into_iter().enumerate().for_each(|(i, place)| rank[place] = i);
        let (mut placed, mut position) = (Vec::new(), 0);
        for letters in split_groups(word, language) {
            let first = position;
            let pieces = letters.into_iter().map(|letter| {
                let own = &found[start + position..][..letter.len()];
                position += letter.len();
                Piece {
                    letter,
                    centre: own.iter().map(|f| (f.left + f.right) / 2.0).sum::<f64>() / own.len() as f64,
                    certainty: own.iter().map(|f| f.certainty).fold(f64::MAX, f64::min),
                    right: 0, left: 0, right_cost: 0.0, left_cost: 0.0, marks: Vec::new(), misnamed: false,
                }
            }).collect();
            placed.push((rank[first], Group { pieces, word: number, labels: Vec::new(), owner: Owner::default() }));
        }
        placed.sort_by_key(|(rank, _)| *rank);
        groups.extend(placed.into_iter().map(|(_, group)| group));
        start += word.len() + 1;
    }
    groups
}

/// Follow the densest row in a sliding window, then smooth it into a gentle curve.
fn find_baseline(ink: &Grid<f32>, pitch: f64) -> Vec<f64> {
    let (height, width) = (ink.height, ink.width);
    let dense = blur(&average_across(ink, (5.0 * pitch) as usize | 1), 0.1, (pitch / 14.0).max(1.0));
    let columns: Vec<usize> = (0..width).step_by((pitch as usize).max(4)).collect();
    let most = dense.rows().flat_map(|row| columns.iter().map(|&x| row[x])).fold(f32::MIN, f32::max) + 1e-6;
    let rows = |k: usize| (0..height).map(|y| dense[(y, columns[k])] / most).collect::<Vec<f32>>();
    // Dynamic programming keeps the baseline from jumping between strokes.
    let jump: Vec<f64> = (0..height).map(|d| 0.6 * (d as f64 / (0.35 * pitch)).powi(2)).collect();
    let mut total: Vec<f64> = rows(0).into_iter().map(f64::from).collect();
    let mut back = Vec::new();
    for k in 1..columns.len() {
        let mut from = vec![0; height];
        let own = rows(k);
        let next = (0..height).map(|y| {
            let mut best = f64::NEG_INFINITY;
            for (before, total) in total.iter().enumerate() {
                let option = total - jump[y.abs_diff(before)];
                if option > best {
                    (best, from[y]) = (option, before);
                }
            }
            best + own[y] as f64
        }).collect();
        total = next;
        back.push(from);
    }
    let last = (0..height).rev().max_by(|&a, &b| total[a].total_cmp(&total[b])).unwrap_or(0);
    let mut path = vec![last];
    back.iter().rev().for_each(|from| path.push(from[path[path.len() - 1]]));
    path.reverse();
    let float = |some: &[usize]| -> Vec<f64> { some.iter().map(|&v| v as f64).collect() };
    let curve = fitted_curve(&float(&columns), &float(&path), (columns.len() - 1).min(3), width);
    curve.into_iter().map(|row| row.clamp(0.0, (height - 1) as f64)).collect()
}

/// Punctuation and the lone hamza can be as small as a dot.
fn is_tiny(group: &Group) -> bool {
    let first = group.pieces[0].letter.first;
    group.pieces.len() == 1 && (first == 'ء' || !is_letter_or_number(first))
}

/// A kaf at the end of a word is written without the long arm.
pub fn has_arm(letter: &Letter) -> bool {
    letter.is(LOOSE_STROKES) && (letter.first != 'ك' || letter.joined_left)
}

/// A line while it is cut.
struct Cutter<'a> {
    labels: Grid<i32>,
    stats: Vec<Stroke>,
    baseline: Vec<f64>,
    pitch: f64,
    stroke: f64,
    groups: Vec<Group>,
    font: &'a BaseFont,
}

impl Cutter<'_> {
    fn baseline_at(&self, x: f64) -> f64 {
        row_at(&self.baseline, x)
    }

    /// Left, top, width, height and area of a stroke.
    fn stat(&self, stroke: usize) -> [f64; 5] {
        self.stats[stroke].map(f64::from)
    }

    /// Which strokes are only dirt, and which are too small to be a letter body (dirt included).
    fn small_strokes(&self, ink: &Grid<f32>, pen: f64) -> (Vec<bool>, Vec<bool>) {
        let longest = (5.2 * pen).max(0.6 * self.pitch);
        let mut darkest = vec![0f32; self.stats.len()];
        for (&label, &v) in self.labels.data.iter().zip(&ink.data) {
            darkest[label as usize] = darkest[label as usize].max(v);
        }
        (0..self.stats.len()).map(|c| {
            let [_, _, width, height, area] = self.stat(c);
            // A paler or tinier blot than any pen dot would otherwise take the place of a real dot.
            let speck = area < 0.4 * self.stroke * self.stroke || darkest[c] < 0.6;
            let small = width.max(height) < (5.2 * self.stroke).max(0.6 * self.pitch) && area < 2.5 * pen * longest;
            (c > 0 && speck, c > 0 && (small || speck)) // the first one is the paper
        }).unzip()
    }

    /// Short strokes above or below the letters are small too: harakat, dots and hamzas.
    fn add_floating_strokes(&self, small: &mut [bool], pen: f64) {
        for (c, small) in small.iter_mut().enumerate().skip(1) {
            let [left, top, width, height, area] = self.stat(c);
            let row = self.baseline_at(left + (width / 2.0).floor());
            let floats = top > row + 0.15 * self.pitch || top + height < row - 0.3 * self.pitch;
            *small |= floats && width.max(height) < 1.1 * self.pitch && area < 2.5 * pen * self.pitch;
        }
    }

    /// Give each group its strokes, both in right-to-left order (dynamic programming).
    fn match_strokes(&mut self, small: &mut [bool]) {
        let middle = |c: usize| self.stats[c][0] as f64 + self.stats[c][2] as f64 / 2.0;
        let mut bodies: Vec<usize> = (1..self.stats.len()).filter(|&c| !small[c]).collect();
        bodies.sort_by(|&a, &b| middle(b).total_cmp(&middle(a)));
        let wanted: Vec<(f64, f64)> = self.groups.iter().map(|group| {
            let centres = || group.pieces.iter().map(|p| p.centre);
            (centres().fold(f64::MAX, f64::min) - 0.5 * self.pitch, centres().fold(f64::MIN, f64::max) + 0.5 * self.pitch)
        }).collect();
        let mismatch = |strokes: &[usize], groups: &[(f64, f64)]| {
            let low = groups.iter().map(|g| g.0).fold(f64::MAX, f64::min);
            let high = groups.iter().map(|g| g.1).fold(f64::MIN, f64::max);
            let start = strokes.iter().map(|&c| self.stats[c][0]).min().unwrap_or(0);
            let end = strokes.iter().map(|&c| self.stats[c][0] + self.stats[c][2]).max().unwrap_or(0);
            ((start as f64 - low).abs() + (end as f64 - high).abs()) / self.pitch * 0.5
        };
        let (n, m) = (bodies.len(), self.groups.len());
        let mut best = Grid::filled(n + 1, m + 1, f64::INFINITY);
        best[(0, 0)] = 0.0;
        let mut steps = Grid::filled(n + 1, m + 1, (0usize, 0usize, 0f64));
        for i in 0..=n {
            for j in 0..=m {
                let mut moves = Vec::new();
                if i < n {
                    moves.push((1, 0, 1.6)); // a stroke that belongs to nothing
                }
                if j < m {
                    moves.push((0, 1, if is_tiny(&self.groups[j]) { 0.4 } else { 2.2 })); // a group that is not there
                }
                if i < n && j < m {
                    for k in 1..=4.min(n - i) {
                        moves.push((k, 1, mismatch(&bodies[i..i + k], &wanted[j..j + 1]) + 0.7 * (k - 1) as f64));
                    }
                    for k in 2..=4.min(m - j) {
                        moves.push((1, k, mismatch(&bodies[i..i + 1], &wanted[j..j + k]) + 0.8 * (k - 1) as f64));
                    }
                }
                for (di, dj, cost) in moves {
                    let total = best[(i, j)] + cost;
                    if total < best[(i + di, j + dj)] {
                        best[(i + di, j + dj)] = total;
                        steps[(i + di, j + dj)] = (di, dj, cost);
                    }
                }
            }
        }
        let (mut i, mut j) = (n, m);
        while (i, j) != (0, 0) {
            let (di, dj, cost) = steps[(i, j)];
            (i, j) = (i - di, j - dj);
            // Groups that touch each other (dj > 1) are left out: their ink cannot be separated safely.
            if di > 0 && dj == 1 && cost < 2.5 {
                self.groups[j].labels = bodies[i..i + di].to_vec();
            }
        }
        self.match_tiny_groups(small);
    }

    /// Look for punctuation and lone hamzas among the small strokes.
    fn match_tiny_groups(&mut self, small: &mut [bool]) {
        for number in 0..self.groups.len() {
            let group = &self.groups[number];
            if !group.labels.is_empty() || !is_tiny(group) {
                continue;
            }
            let centre = group.pieces[0].centre;
            let distance = |c: usize| {
                let [left, top, width, height, _] = self.stat(c);
                let middle = left + width / 2.0;
                let near = (middle - centre).abs() < 0.6 * self.pitch
                    && top + height / 2.0 > self.baseline_at(middle) - 0.9 * self.pitch;
                near.then_some((middle - centre).abs())
            };
            let near = (0..small.len()).filter(|&c| small[c]).filter_map(|c| Some((c, distance(c)?)));
            if let Some((pick, _)) = near.min_by(|a, b| a.1.total_cmp(&b.1)) {
                self.groups[number].labels = vec![pick];
                small[pick] = false;
            }
        }
    }

    /// Take a stroke that stands apart from the rest of its group out of the group.
    fn leave_out_neighbours(&mut self) {
        for number in 0..self.groups.len() {
            let mut others = self.groups[number].labels.clone();
            let area = |some: &[usize]| some.iter().map(|&c| self.stats[c][4] as f64).sum::<f64>();
            let Some(&main) = others.iter().rev().max_by_key(|&&c| self.stats[c][4]) else { continue };
            others.retain(|&c| c != main);
            let mut together = vec![main];
            let mut next = 0;
            while next < together.len() { // grows while strokes that touch it are found
                let [left, _, width, _, _] = self.stat(together[next]);
                let touches = |&o: &usize| {
                    let [other, _, wide, _, _] = self.stat(o);
                    (other - left - width).max(left - other - wide) < 1.5 * self.stroke
                };
                let (near, far): (Vec<usize>, Vec<usize>) = others.iter().partition(|o| touches(o));
                together.extend(near);
                others = far;
                next += 1;
            }
            // When much is left over, nobody knows which part is the letter.
            let known = area(&others) < 0.5 * area(&together);
            self.groups[number].labels = if known { together } else { Vec::new() };
        }
    }

    /// A letter body is one stroke. A short loose stroke away from the writing line is a dash-like dot or a hamza,
    /// except over kaf and tah, whose upper stroke may be loose.
    fn release_loose_strokes(&mut self, small: &mut [bool], vowel_marks: bool) {
        for number in 0..self.groups.len() {
            let group = &self.groups[number];
            if group.labels.len() < 2 || group.pieces.iter().any(|p| p.letter.is(LOOSE_STROKES)) {
                continue;
            }
            let main = *group.labels.iter().rev().max_by_key(|&&c| self.stats[c][4]).unwrap();
            let loose = |c: usize| {
                let [x, y, width, height, area] = self.stat(c);
                let row = self.baseline_at(x + width / 2.0);
                let floats = y > row + 0.15 * self.pitch || y + height < row - 0.3 * self.pitch;
                // With harakat, a fatha beside a letter is likelier than a letter in two parts.
                c != main && (floats || vowel_marks) && width.max(height) < 1.1 * self.pitch
                    && area < 0.5 * self.stats[main][4] as f64
            };
            let (gone, kept): (Vec<usize>, Vec<usize>) = group.labels.iter().partition(|&&c| loose(c));
            gone.into_iter().for_each(|c| small[c] = true);
            self.groups[number].labels = kept;
        }
    }

    /// Take the loose arm of an Urdu kaf or gaf out of the group beside it, which it often leans over.
    fn release_arms(&mut self, small: &mut [bool]) {
        for number in 0..self.groups.len() {
            let group = &self.groups[number];
            if group.labels.len() < 2 || group.pieces.iter().any(|p| p.letter.is(LOOSE_STROKES)) {
                continue;
            }
            let main = *group.labels.iter().rev().max_by_key(|&&c| self.stats[c][3]).unwrap(); // the tallest one
            let is_arm = |c: usize| {
                let [x, y, width, height, _] = self.stat(c);
                c != main && y + height < self.baseline_at(x + width / 2.0) - 0.6 * self.pitch && width.max(height) < 1.5 * self.pitch
            };
            let (arms, kept): (Vec<usize>, Vec<usize>) = group.labels.iter().partition(|&&c| is_arm(c));
            arms.into_iter().for_each(|c| small[c] = true);
            self.groups[number].labels = kept;
        }
    }

    /// Choose the columns where the pen joins one letter to the next (dynamic programming).
    fn cut_group(&mut self, number: usize) {
        let labels = self.groups[number].labels.clone();
        let boxes = || labels.iter().map(|&c| self.stats[c].map(|v| v as usize));
        let (left, top) = (boxes().map(|b| b[0]).min().unwrap(), boxes().map(|b| b[1]).min().unwrap());
        let (right, bottom) = (boxes().map(|b| b[0] + b[2]).max().unwrap(), boxes().map(|b| b[1] + b[3]).max().unwrap());
        let mut mask = self.labels.part(top, bottom, left, right).map(|label| labels.contains(&(label as usize)) as u8);
        let (pitch, stroke) = (self.pitch, self.stroke);
        let group = &mut self.groups[number];
        let last = group.pieces.len() - 1;
        let whole = (left, mask.width);
        // A cut from top to bottom would give the tail of a last ے to the letters above it.
        let tail = if group.pieces[last].letter.turns_back() { tail_below(&mask, stroke) } else { Vec::new() };
        tail.iter().for_each(|&place| mask[place] = 0);
        let (left, right) = match mask.bounds(|v| v > 0) {
            Some([_, _, first, end]) if !tail.is_empty() => {
                mask = mask.part(0, mask.height, first, end);
                (left + first, left + end)
            }
            _ => (left, right),
        };
        let width = right - left;
        group.pieces[0].right = right as i64;
        group.pieces[last].left = left as i64;
        if last == 0 {
            group.owner = Owner { top, left, grid: mask };
            return;
        }
        let ink_cost = cost_of_cutting(&mask, top, &self.baseline[left..right], stroke);
        let centres: Vec<f64> = group.pieces.iter().map(|p| p.centre).collect();
        let peaks = spread_inside(centres, left as f64, right as f64);
        // Usual proportions of the letters, scaled to the width of this group.
        let usual: Vec<f64> = group.pieces.iter().map(|p| self.font.shape(&p.letter).width as f64).collect();
        let all: f64 = usual.iter().sum();
        let width_cost = |k: usize, wide: usize| {
            0.5 * ((wide.max(1) as f64) / (usual[k] * (width as f64 / all))).ln().powi(2)
        };
        let narrowest = (stroke as usize).max(2);
        let (mut total, mut back) = (Vec::new(), Vec::new());
        for k in 0..last {
            let target = (peaks[k] + peaks[k + 1]) / 2.0;
            let room = (0.5 * pitch).max((peaks[k] - peaks[k + 1]) / 2.0);
            let cost = |x: usize| ink_cost[x] + 0.9 * (((left + x) as f64 - target).abs() / room).powi(2);
            if k == 0 {
                total = (0..width).map(|x| {
                    if (width - x) as f64 >= stroke { cost(x) + width_cost(0, width - x) } else { f64::INFINITY }
                }).collect();
                continue;
            }
            let by_width: Vec<f64> = (0..=width).map(|wide| width_cost(k, wide)).collect();
            let mut from = vec![0; width];
            total = (0..width).map(|x| {
                let mut best = f64::INFINITY;
                for before in x + narrowest..width {
                    let option = total[before] + by_width[before - x];
                    if option < best {
                        (best, from[x]) = (option, before);
                    }
                }
                best + cost(x)
            }).collect();
            back.push(from);
        }
        for (x, total) in total.iter_mut().enumerate() {
            *total = if x as f64 >= stroke { *total + width_cost(last, x) } else { f64::INFINITY };
        }
        let mut x = (0..width).min_by(|&a, &b| total[a].total_cmp(&total[b])).unwrap();
        if !total[x].is_finite() {
            group.labels.clear();
            return;
        }
        for k in (0..last).rev() {
            group.pieces[k].left = (left + x) as i64;
            group.pieces[k + 1].right = (left + x) as i64;
            group.pieces[k].left_cost = ink_cost[x];
            group.pieces[k + 1].right_cost = ink_cost[x];
            if k > 0 {
                x = back[k - 1][x];
            }
        }
        let grid = share_strokes(mask, &mut group.pieces, top, left, &self.baseline);
        let before = left - whole.0;
        let mut grid = grid.padded(0, 0, before, whole.1 - before - width);
        tail.iter().for_each(|&place| grid[place] = last as u8 + 1);
        group.owner = Owner { top, left: whole.0, grid };
    }

    /// Give each dot or hamza to the nearest letter that needs one on that side.
    ///
    /// With `dot_size`, for lines with harakat, a longer stroke is not taken for dots written as a dash.
    fn give_marks(&mut self, dots: &[usize], pen: f64, dot_size: Option<f64>) {
        let owners: Vec<(usize, usize, (Side, Kind))> = self.groups.iter().enumerate().filter(|(_, g)| !g.labels.is_empty())
            .flat_map(|(g, group)| group.pieces.iter().enumerate().filter_map(move |(k, p)| Some((g, k, p.letter.mark()?)))).collect();
        let mut pairs = Vec::new();
        for (number, &(g, k, (side, kind))) in owners.iter().enumerate() {
            let piece = &self.groups[g].pieces[k];
            let span = dot_size.map(|_| self.span(g, k));
            for &c in dots {
                let [left, top, width, height, _] = self.stat(c);
                let x = left + width / 2.0;
                let below = top + height / 2.0 - self.baseline_at(x);
                let line_above_or_below = !(-MARK_ABOVE * self.pitch < below && below < MARK_BELOW * self.pitch);
                let wrong_side = match side {
                    Side::Above => below > 2.5 * self.stroke,
                    Side::Below => below < -self.stroke,
                };
                if line_above_or_below || wrong_side {
                    continue;
                }
                let (from, to) = (piece.left as f64, piece.right as f64);
                let distance = (from - x).max(x - to).max(0.0) + 0.35 * (x - (from + to) / 2.0).abs();
                let mut away = 0.0;
                if let (Some(size), Some((first, last))) = (dot_size, span) {
                    if dots_of(kind) > 0 && width.max(height) > size {
                        continue;
                    }
                    // Harakat stand further from the letter than its own dots or hamza.
                    away = (first as f64 - (top + height)).max(top - last as f64).max(0.0);
                }
                pairs.push((distance + away, distance, number, c));
            }
        }
        pairs.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.total_cmp(&b.1)).then(a.2.cmp(&b.2)).then(a.3.cmp(&b.3)));
        let mut used = vec![false; self.stats.len()];
        for (_, distance, number, c) in pairs {
            let (g, k, (_, kind)) = owners[number];
            let limit = match kind { Kind::One | Kind::Hamza | Kind::Hook => 1, Kind::Two | Kind::Madda | Kind::Tah => 2, Kind::Three => 3 };
            let marks = &mut self.groups[g].pieces[k].marks;
            if !used[c] && distance <= self.pitch && marks.len() < limit {
                marks.push(c);
                used[c] = true;
            }
        }
        for (g, k, (_, kind)) in owners {
            let marks = &self.groups[g].pieces[k].marks;
            let too_few = dot_size.is_some() && marks.len() < dots_of(kind).max(1);
            if !marks.is_empty() && (too_few || !self.marks_are_complete(marks, kind, pen)) {
                self.groups[g].pieces[k].marks.clear();
            }
        }
    }

    /// First and last row of a piece.
    fn span(&self, group: usize, piece: usize) -> (usize, usize) {
        self.groups[group].owner.bounds(piece).map_or((0, self.labels.height), |[top, bottom, _, _]| (top, bottom - 1))
    }

    /// Two or three dots may be joined into a dash, but one small dot means that others were missed.
    fn marks_are_complete(&self, marks: &[usize], kind: Kind, pen: f64) -> bool {
        let size: Vec<f64> = marks.iter().map(|&c| self.stats[c][2].max(self.stats[c][3]) as f64 / pen).collect();
        match kind {
            Kind::One => size[0] < 3.5,
            Kind::Two => size.len() == 2 || size[0] >= 2.0,
            Kind::Three => size.len() == 3 || size.iter().sum::<f64>() >= 3.0,
            Kind::Hamza => {
                // A hamza bends. A flat dash would turn أ into آ, an upright one looks like a dot.
                let [x, y, width, height, _] = self.stats[marks[0]];
                let own = |&(x, y): &(i32, i32)| self.labels[(y as usize, x as usize)] == marks[0] as i32;
                let points: Vec<(i32, i32)> = (y..y + height).flat_map(|y| (x..x + width).map(move |x| (x, y))).filter(own).collect();
                let flat = ((height - 1) as f64) < 0.55 * (width - 1) as f64;
                !flat && narrow_side(&points) + 1.0 >= 2.0 * pen && size[0] >= 1.6
            }
            Kind::Madda | Kind::Tah | Kind::Hook => size[0] >= 1.6, // a small stroke, not a dot
        }
    }

    /// Which strokes belong to a letter, as its body or as its dots.
    fn claimed(&self) -> Vec<bool> {
        let mut claimed = vec![false; self.stats.len()];
        self.groups.iter().flat_map(|g| g.labels.iter().chain(g.pieces.iter().flat_map(|p| &p.marks))).for_each(|&c| claimed[c] = true);
        claimed
    }

    /// Give each free slanted stroke above the writing to the kaf, gaf or tah whose top is nearest to its lower end.
    ///
    /// Urdu has many more of them than Arabic, and they often start well to the right of their letter.
    fn attach_arms(&mut self) {
        let claimed = self.claimed();
        let mut tops = Vec::new(); // group, piece, and row and column of its highest pixel
        for (g, group) in self.groups.iter().enumerate() {
            let Owner { top, left, grid } = &group.owner;
            for k in (0..group.pieces.len()).filter(|&k| group.pieces[k].letter.is(LOOSE_STROKES)) {
                if let Some(place) = grid.data.iter().position(|&v| v as usize == k + 1) {
                    tops.push((g, k, (top + place / grid.width) as f64, (left + place % grid.width) as f64));
                }
            }
        }
        for c in (1..self.stats.len()).filter(|&c| !claimed[c]) {
            let [x, y, width, height, _] = self.stat(c);
            if width.max(height) < 2.5 * self.stroke || width.max(height) >= 2.0 * self.pitch {
                continue;
            }
            let distance = |&(_, _, row, column): &(usize, usize, f64, f64)| (column - x).hypot(row - (y + height));
            let Some(&nearest) = tops.iter().min_by(|a, b| distance(a).total_cmp(&distance(b))) else { return };
            let (g, k, row, _) = nearest;
            if distance(&nearest) < 0.8 * self.pitch && y < row + self.stroke {
                let group = &mut self.groups[g];
                group.owner.add(&self.labels, &self.stats, c, k);
                group.labels.push(c);
            }
        }
    }

    /// A stroke that nothing claimed, right above a kaf or tah, is the missing part of that letter.
    ///
    /// With `near` a flat stroke must almost touch the letter, because it could also be a haraka.
    fn attach_upper_strokes(&mut self, small: &[bool], near: bool) {
        let claimed = self.claimed();
        let places: Vec<(usize, usize)> = self.groups.iter().enumerate().filter(|(_, g)| !g.labels.is_empty())
            .flat_map(|(g, group)| group.pieces.iter().enumerate().filter(|(_, p)| p.letter.is(LOOSE_STROKES)).map(move |(k, _)| (g, k)))
            .collect();
        for c in 1..self.stats.len() {
            let [x, y, width, height, area] = self.stat(c);
            if claimed[c] || width >= 2.5 * self.pitch || area < 0.4 * self.stroke * self.stroke {
                continue;
            }
            if small[c] && y + height / 2.0 > self.baseline_at(x + width / 2.0) - 2.5 * self.stroke {
                continue;
            }
            for &(g, k) in &places {
                let piece = &self.groups[g].pieces[k];
                let reach = 3.0 * self.stroke;
                let top = self.span(g, k).0 as f64;
                let touches = top - (y + height) <= self.stroke;
                if near && !(has_arm(&piece.letter) && (touches || height > 0.5 * self.pitch)) {
                    continue;
                }
                if near && y >= top {
                    continue; // it stands beside the letter, such as the shadda of the letter before
                }
                if (x + width).min(piece.right as f64 + reach) - x.max(piece.left as f64 - reach) > 0.5 * width {
                    let group = &mut self.groups[g];
                    group.owner.add(&self.labels, &self.stats, c, k);
                    group.labels.push(c);
                    break;
                }
            }
        }
    }
}

fn dots_of(kind: Kind) -> usize {
    match kind { Kind::One => 1, Kind::Two => 2, Kind::Three => 3, _ => 0 }
}

/// The pixels of the stroke of a last ے that runs back under its word, or none if it does not run apart from the other ink.
fn tail_below(mask: &Grid<u8>, stroke: f64) -> Vec<(usize, usize)> {
    let columns: Vec<Vec<(usize, usize)>> = (0..mask.width).map(|x| {
        runs_in(&(0..mask.height).map(|y| mask[(y, x)]).collect::<Vec<u8>>())
    }).collect();
    let (mut best, mut start) = (0..0, 0);
    while start < columns.len() {
        let mut end = start;
        if columns[start].len() > 1 {
            while let Some(&(top, bottom)) = columns.get(end).and_then(|runs| runs.last()) {
                let touches = |&(before, after): &(usize, usize)| top <= after && bottom >= before;
                if (bottom - top) as f64 > 2.5 * stroke || end > start && !columns[end - 1].last().is_some_and(touches) {
                    break;
                }
                end += 1;
            }
        }
        if end - start > best.len() {
            best = start..end;
        }
        start = end.max(start + 1);
    }
    if (best.len() as f64) < 3.0 * stroke {
        return Vec::new();
    }
    best.flat_map(|x| columns[x].last().map(|&(top, bottom)| (top..bottom).map(move |y| (y, x))).into_iter().flatten()).collect()
}

/// Per column: letters join in one thin stroke, on or just above the writing line.
fn cost_of_cutting(body: &Grid<u8>, top: usize, baseline: &[f64], stroke: f64) -> Vec<f64> {
    (0..body.width).map(|x| {
        let (mut thickness, mut rows, mut strokes, mut before) = (0usize, 0usize, 0, 0);
        for y in 0..body.height {
            let v = body[(y, x)];
            thickness += v as usize;
            rows += v as usize * (top + y);
            strokes += (v > before) as usize;
            before = v;
        }
        if thickness == 0 {
            return 0.3;
        }
        let below = (rows as f64 / thickness as f64 - baseline[x]) / stroke;
        // Thin ink below the writing line is the bottom of a bowl (ya, nun), not a joint.
        0.6 * (thickness as f64 / stroke - 1.2).max(0.0) + if strokes > 1 { 0.3 } else { 0.0 } + 0.12 * below.abs()
            + 0.5 * (below - 0.7).max(0.0)
    }).collect()
}

/// The reader's peaks can lie outside the stroke; then squeeze them in evenly.
fn spread_inside(peaks: Vec<f64>, left: f64, right: f64) -> Vec<f64> {
    let last = peaks.len() - 1;
    if peaks[0] <= right && peaks[last] >= left && peaks.windows(2).all(|pair| pair[1] < pair[0]) {
        return peaks;
    }
    let margin = 0.1 * (right - left);
    let (low, high) = peaks.iter().fold((f64::MAX, f64::MIN), |(low, high), &v| (low.min(v), high.max(v)));
    if low == high {
        let (from, to) = (right - margin, left + margin);
        return (0..=last).map(|k| from + (to - from) / last as f64 * k as f64).collect();
    }
    interpolate(peaks.into_iter(), &[low, high], &[left + margin, right - margin])
}

/// Decide which letter owns each pixel after snipping only the joining strokes.
///
/// A straight cut from top to bottom would slice the arm of a kaf that hangs over the next letter. Snipping the joint
/// and following what stays connected keeps such arms whole. The mask begins at row `top` and column `left` of the line.
fn share_strokes(mask: Grid<u8>, letters: &mut [Piece], top: usize, left: usize, baseline: &[f64]) -> Grid<u8> {
    let mut snipped = mask.clone();
    let mut joints = Vec::new();
    for (k, piece) in letters[..letters.len() - 1].iter().enumerate() {
        let x = piece.left as usize - left;
        let column: Vec<u8> = (0..mask.height).map(|y| mask[(y, x)]).collect();
        let away = |run: &(usize, usize)| ((run.0 + run.1 - 1) as f64 / 2.0 + top as f64 - baseline[left + x]).abs();
        if let Some(joint) = runs_in(&column).into_iter().min_by(|a, b| away(a).total_cmp(&away(b))) {
            (joint.0..joint.1).for_each(|y| snipped[(y, x)] = 0);
            joints.push((k, x, joint));
        }
    }
    let mut owner = mask;
    for y in 0..owner.height {
        for (k, piece) in letters.iter().enumerate() {
            let own = (piece.left as usize).max(left) - left..(piece.right as usize).max(left) - left;
            owner.row_mut(y)[own].iter_mut().filter(|v| **v > 0).for_each(|v| *v = k as u8 + 1);
        }
    }
    // Only sides count, not corners, so that the one-pixel snip really separates the two sides.
    let (parts, stats) = pieces(&snipped, |v| v > 0, false);
    let mut touching = vec![Vec::new(); stats.len()];
    for &(k, x, (from, to)) in &joints {
        let mut touch = |x: usize, piece: usize| (from..to).for_each(|y| {
            let own = &mut touching[parts[(y, x)] as usize];
            if !own.contains(&piece) {
                own.push(piece);
            }
        });
        if x > 0 {
            touch(x - 1, k + 1);
        }
        if x + 1 < parts.width {
            touch(x + 1, k);
        }
    }
    for some in &touching[1..] {
        if some.len() > 1 {
            // A loop that one snip cannot open: both neighbours of that joint are badly cut.
            for &(k, _, _) in joints.iter().filter(|(k, _, _)| some.contains(k) && some.contains(&(k + 1))) {
                letters[k].left_cost += 1.0;
                letters[k + 1].right_cost += 1.0;
            }
        }
    }
    for (owner, &part) in owner.data.iter_mut().zip(&parts.data).filter(|(_, part)| **part > 0) {
        if let [only] = touching[part as usize][..] {
            *owner = only as u8 + 1;
        }
    }
    owner
}
