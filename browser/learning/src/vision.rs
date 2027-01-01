//! The functions of OpenCV that learning needs, with the results that version 5.1 gives in Python.
//! tests/engine/test_learning_parts.py compares them.
use crate::grid::Grid;
use crate::numbers::round;
use std::ops::Range;

// ---------- thinning ----------
/// Peels a shape until lines of one pixel remain (Zhang and Suen), and returns their rows and columns. This one is not from
/// OpenCV but from murmurink/handwriting/base_font.py.
pub fn thin(shape: &Grid<u8>) -> Vec<(i64, i64)> {
    // The eight neighbours, clockwise from the one above.
    const AROUND: [(i64, i64); 8] = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)];
    let mut left: Vec<(i64, i64)> = (0..shape.height).flat_map(|y| (0..shape.width).map(move |x| (y, x)))
        .filter(|&place| shape[place] > 0).map(|(y, x)| (y as i64, x as i64)).collect();
    let mut image = shape.clone();
    loop {
        let before = left.len();
        for first in [true, false] {
            let is_edge = |&(y, x): &(i64, i64)| {
                let near = AROUND.map(|(down, along)| {
                    let (y, x) = (y + down, x + along);
                    let is_inside = (0..image.height as i64).contains(&y) && (0..image.width as i64).contains(&x);
                    is_inside && image[(y as usize, x as usize)] > 0
                });
                let turns = (0..8).filter(|&i| !near[i] && near[(i + 1) % 8]).count();
                let [north, _, east, _, south, _, west, _] = near;
                let is_open = if first { !(north && east && south) && !(east && south && west) }
                    else { !(north && east && west) && !(north && south && west) };
                (2..=6).contains(&near.iter().filter(|&&v| v).count()) && turns == 1 && is_open
            };
            let (gone, kept): (Vec<_>, Vec<_>) = left.into_iter().partition(is_edge);
            gone.into_iter().for_each(|(y, x)| image[(y as usize, x as usize)] = 0);
            left = kept;
        }
        if left.len() == before {
            return left;
        }
    }
}

// ---------- resizing ----------
/// For each new pixel: which old ones it covers, and the share of each.
struct Cover {
    ranges: Vec<Range<usize>>, // of `parts`, for each new pixel
    parts: Vec<(usize, f32)>, // old pixel and its share
}

fn cover(from: usize, to: usize, scale: f64) -> Cover {
    let (mut ranges, mut parts) = (Vec::with_capacity(to), Vec::new());
    for place in 0..to {
        let (start, end) = (place as f64 * scale, (place + 1) as f64 * scale);
        let whole = scale.min(from as f64 - start);
        let last = (end.floor() as usize).min(from - 1);
        let first = (start.ceil() as usize).min(last);
        let begin = parts.len();
        if first as f64 - start > 1e-3 {
            parts.push((first - 1, ((first as f64 - start) / whole) as f32));
        }
        parts.extend((first..last).map(|pixel| (pixel, (1.0 / whole) as f32)));
        if end - last as f64 > 1e-3 {
            parts.push((last, ((end - last as f64).min(1.0).min(whole) / whole) as f32));
        }
        ranges.push(begin..parts.len());
    }
    Cover { ranges, parts }
}

/// Shrinks a picture whose rows come one after the other, so that the large one never has to be in memory.
/// Each new pixel is the average of the old ones that it covers (INTER_AREA).
pub struct Shrinker {
    across: Cover,
    down: Cover,
    sums: Vec<f32>,
    line: Vec<f32>,
    rows_seen: usize,
    rows_done: usize,
    whole_steps: bool, // every new pixel covers the same number of whole old ones
}

impl Shrinker {
    /// `scale`: old pixels per new one, down and across.
    pub fn new(from: (usize, usize), to: (usize, usize), scale: (f64, f64)) -> Shrinker {
        let whole = |scale: f64| (scale - scale.round()).abs() < f64::EPSILON;
        Shrinker {
            across: cover(from.1, to.1, scale.1),
            down: cover(from.0, to.0, scale.0),
            sums: vec![0.0; to.1],
            line: vec![0.0; to.1],
            rows_seen: 0,
            rows_done: 0,
            whole_steps: whole(scale.0) && whole(scale.1),
        }
    }

    /// Takes the next old row, and hands over each new row that is complete.
    pub fn add<T: Copy + Into<f32>>(&mut self, row: &[T], mut done: impl FnMut(usize, &[f32])) {
        for (sum, range) in self.line.iter_mut().zip(&self.across.ranges) {
            let parts = &self.across.parts[range.clone()];
            *sum = if self.whole_steps {
                parts.iter().fold(0.0, |sum, &(pixel, _)| sum + row[pixel].into())
            } else {
                parts.iter().fold(0.0, |sum, &(pixel, share)| sum + row[pixel].into() * share)
            };
        }
        // An old row can lie on the border between two new ones.
        while let Some(range) = self.down.ranges.get(self.rows_done) {
            let parts = &self.down.parts[range.clone()];
            let Some(&(_, share)) = parts.iter().find(|(pixel, _)| *pixel == self.rows_seen) else { break };
            let share = if self.whole_steps { 1.0 } else { share };
            self.sums.iter_mut().zip(&self.line).for_each(|(sum, v)| *sum += v * share);
            if parts.last().is_some_and(|&(pixel, _)| pixel > self.rows_seen) {
                break;
            }
            if self.whole_steps {
                // At the right and lower edge, a new pixel may cover fewer old ones than elsewhere.
                for (sum, range) in self.sums.iter_mut().zip(&self.across.ranges) {
                    *sum *= (1.0 / (parts.len() * range.len()) as f64) as f32;
                }
            }
            done(self.rows_done, &self.sums);
            self.sums.fill(0.0);
            self.rows_done += 1;
        }
        self.rows_seen += 1;
    }
}

pub fn shrink<T: Copy + Default + Into<f32>>(picture: &Grid<T>, height: usize, width: usize, scale: (f64, f64)) -> Grid<f32> {
    let mut out = Grid::new(height, width);
    let mut shrinker = Shrinker::new((picture.height, picture.width), (height, width), scale);
    picture.rows().for_each(|row| shrinker.add(row, |y, line| out.row_mut(y).copy_from_slice(line)));
    out
}

/// The scale that OpenCV uses when it is told the new size.
pub fn scale_to(from: (usize, usize), to: (usize, usize)) -> (f64, f64) {
    (1.0 / (to.0 as f64 / from.0 as f64), 1.0 / (to.1 as f64 / from.1 as f64))
}

pub fn to_byte(v: f32) -> u8 {
    v.round_ties_even() as u8
}

/// Makes a picture larger, with values between the old pixels (INTER_LINEAR), one row at a time.
pub struct Enlarger<'a> {
    picture: &'a Grid<f32>,
    across: Vec<(usize, f32)>, // left neighbour, and the share of the right one
    down: Vec<(usize, f32)>, // the same for the rows
}

fn between(from: usize, to: usize) -> Vec<(usize, f32)> {
    let scale = from as f64 / to as f64;
    (0..to).map(|place| {
        let at = ((place as f64 + 0.5) * scale - 0.5) as f32;
        let left = at.floor();
        if left < 0.0 { (0, 0.0) } else if left as usize >= from - 1 { (from - 1, 0.0) } else { (left as usize, at - left) }
    }).collect()
}

impl Enlarger<'_> {
    pub fn new(picture: &Grid<f32>, height: usize, width: usize) -> Enlarger<'_> {
        Enlarger { picture, across: between(picture.width, width), down: between(picture.height, height) }
    }

    pub fn row(&self, y: usize, out: &mut [f32]) {
        let (above, share) = self.down[y];
        let below = (above + 1).min(self.picture.height - 1);
        let (above, below) = (self.picture.row(above), self.picture.row(below));
        for (out, &(left, part)) in out.iter_mut().zip(&self.across) {
            let right = (left + 1).min(above.len() - 1);
            let a = above[left] * (1.0 - part) + above[right] * part;
            let b = below[left] * (1.0 - part) + below[right] * part;
            *out = a * (1.0 - share) + b * share;
        }
    }
}

/// Another size, as INTER_AREA gives it: new pixels are the average of the old ones that they cover. If the picture
/// grows in either direction, OpenCV takes at most two old ones in both.
pub fn resize_by_area(picture: &Grid<f32>, height: usize, width: usize) -> Grid<f32> {
    let from = (picture.height, picture.width);
    let scale = scale_to(from, (height, width));
    if scale.0 >= 1.0 && scale.1 >= 1.0 {
        return shrink(picture, height, width, scale);
    }
    let neighbours = |from: usize, to: usize, scale: f64| -> Vec<(usize, f32)> {
        (0..to).map(|place| {
            let left = (place as f64 * scale).floor() as usize;
            let share = ((place + 1) as f64 - (left + 1) as f64 * (to as f64 / from as f64)) as f32;
            let share = if share <= 0.0 { 0.0 } else { share - share.floor() };
            if left + 1 >= from { (from - 1, 0.0) } else { (left, share) }
        }).collect()
    };
    let mut out = Grid::new(height, width);
    let enlarger = Enlarger { picture, across: neighbours(from.1, width, scale.1), down: neighbours(from.0, height, scale.0) };
    (0..height).for_each(|y| enlarger.row(y, out.row_mut(y)));
    out
}

/// The old pixel for each new one (INTER_NEAREST).
pub fn nearest(from: usize, to: usize) -> Vec<usize> {
    let scale = from as f64 / to as f64;
    (0..to).map(|place| ((place as f64 * scale).floor() as usize).min(from - 1)).collect()
}

/// Makes a picture larger with a cubic curve through four neighbours in both directions (INTER_CUBIC).
pub fn enlarge_cubic(picture: &Grid<f32>, height: usize, width: usize) -> Grid<f32> {
    let weights = |from: usize, to: usize| -> Vec<([usize; 4], [f32; 4])> {
        let scale = from as f64 / to as f64;
        (0..to).map(|place| {
            let at = ((place as f64 + 0.5) * scale - 0.5) as f32;
            let left = at.floor();
            let (x, a) = (at - left, -0.75f32);
            let first = ((a * (x + 1.0) - 5.0 * a) * (x + 1.0) + 8.0 * a) * (x + 1.0) - 4.0 * a;
            let second = ((a + 2.0) * x - (a + 3.0)) * x * x + 1.0;
            let third = ((a + 2.0) * (1.0 - x) - (a + 3.0)) * (1.0 - x) * (1.0 - x) + 1.0;
            let pixels = std::array::from_fn(|k| (left as i64 - 1 + k as i64).clamp(0, from as i64 - 1) as usize);
            (pixels, [first, second, third, 1.0 - first - second - third])
        }).collect()
    };
    let across = weights(picture.width, width);
    let mut wide = Grid::new(picture.height, width);
    for y in 0..picture.height {
        let row = picture.row(y);
        for (out, (pixels, shares)) in wide.row_mut(y).iter_mut().zip(&across) {
            *out = (0..4).map(|k| row[pixels[k]] * shares[k]).sum();
        }
    }
    let mut out = Grid::new(height, width);
    for (y, (rows, shares)) in weights(picture.height, height).iter().enumerate() {
        let out = out.row_mut(y);
        for k in 0..4 {
            out.iter_mut().zip(wide.row(rows[k])).for_each(|(out, v)| *out += v * shares[k]);
        }
    }
    out
}

// ---------- the largest and the smallest value around each pixel ----------
/// Replaces each value by the best one from `before` places before it to `after` places after it.
fn best_nearby<T: Copy>(line: &mut [T], before: usize, after: usize, better: impl Fn(T, T) -> bool, queue: &mut Vec<(usize, T)>) {
    // The candidates that can still become the best one, the best first.
    queue.clear();
    let (mut first, count, mut next) = (0, line.len(), 0);
    for place in 0..count {
        while next < count && next <= place + after {
            let value = line[next];
            while queue.len() > first && !better(queue[queue.len() - 1].1, value) {
                queue.pop();
            }
            queue.push((next, value));
            next += 1;
        }
        while queue[first].0 + before < place {
            first += 1;
        }
        line[place] = queue[first].1;
    }
}

fn best_in_box<T: Copy + Default + PartialOrd>(picture: &mut Grid<T>, height: usize, width: usize, better: fn(T, T) -> bool) {
    let mut queue = Vec::new();
    if width > 1 {
        for y in 0..picture.height {
            best_nearby(picture.row_mut(y), width / 2, width - 1 - width / 2, better, &mut queue);
        }
    }
    if height > 1 {
        // Several columns at a time, which is much faster than single ones.
        const TOGETHER: usize = 16;
        let mut lines = vec![T::default(); TOGETHER * picture.height];
        for left in (0..picture.width).step_by(TOGETHER) {
            let count = TOGETHER.min(picture.width - left);
            for y in 0..picture.height {
                for k in 0..count {
                    lines[k * picture.height + y] = picture.data[y * picture.width + left + k];
                }
            }
            for line in lines.chunks_exact_mut(picture.height).take(count) {
                best_nearby(line, height / 2, height - 1 - height / 2, better, &mut queue);
            }
            for y in 0..picture.height {
                for k in 0..count {
                    picture.data[y * picture.width + left + k] = lines[k * picture.height + y];
                }
            }
        }
    }
}

/// The largest value in a box around each pixel.
pub fn dilate<T: Copy + Default + PartialOrd>(picture: &mut Grid<T>, height: usize, width: usize) {
    best_in_box(picture, height, width, |a, b| a > b);
}

/// The smallest value in a box around each pixel.
pub fn erode<T: Copy + Default + PartialOrd>(picture: &mut Grid<T>, height: usize, width: usize) {
    best_in_box(picture, height, width, |a, b| a < b);
}

/// How far a disc of this size reaches to both sides, for each of its rows (MORPH_ELLIPSE).
fn disc_reach(size: usize) -> Vec<usize> {
    let radius = (size / 2) as i64;
    let square = if radius > 0 { 1.0 / (radius * radius) as f64 } else { 0.0 };
    (0..size as i64).map(|row| {
        let from_middle = row - radius;
        round(radius as f64 * (((radius * radius - from_middle * from_middle) as f64) * square).sqrt()) as usize
    }).collect()
}

/// Marks every pixel that a disc around a marked pixel reaches. `mask` has ones and zeros.
pub fn dilate_disc(mask: &Grid<u8>, size: usize) -> Grid<u8> {
    let reach = disc_reach(size);
    let radius = size / 2;
    let mut out = Grid::new(mask.height, mask.width);
    let mut changes = vec![0i32; mask.width + 1];
    // The runs of ones in each row, because a run widens as a whole.
    let runs: Vec<Vec<(usize, usize)>> = mask.rows().map(runs_in).collect();
    for y in 0..mask.height {
        changes.fill(0);
        for near in y.saturating_sub(radius)..(y + radius + 1).min(mask.height) {
            let side = reach[near + radius - y];
            for &(start, end) in &runs[near] {
                changes[start.saturating_sub(side)] += 1;
                changes[(end + side).min(mask.width)] -= 1;
            }
        }
        let mut open = 0;
        for (out, change) in out.row_mut(y).iter_mut().zip(&changes) {
            open += change;
            *out = (open > 0) as u8;
        }
    }
    out
}

/// Keeps a pixel only if the whole disc around it is marked. What lies outside of the picture counts as marked.
pub fn erode_disc(mask: &Grid<u8>, size: usize) -> Grid<u8> {
    let mut rest = dilate_disc(&mask.map(|v| 1 - v), size);
    rest.data.iter_mut().for_each(|v| *v = 1 - *v);
    rest
}

/// Start and end of each stretch of marked pixels.
pub fn runs_in(row: &[u8]) -> Vec<(usize, usize)> {
    let mut runs = Vec::new();
    let mut start = None;
    for (x, &v) in row.iter().chain([&0]).enumerate() {
        match (v != 0, start) {
            (true, None) => start = Some(x),
            (false, Some(from)) => {
                runs.push((from, x));
                start = None;
            }
            _ => {}
        }
    }
    runs
}

// ---------- blurring ----------
/// The weights of a Gaussian blur, for `size` pixels.
fn bell(size: usize, sigma: f64) -> Vec<f64> {
    let middle = (size - 1) as f64 / 2.0;
    let mut weights: Vec<f64> = (0..size).map(|i| (-0.5 / (sigma * sigma) * (i as f64 - middle).powi(2)).exp()).collect();
    let total: f64 = weights.iter().sum();
    weights.iter_mut().for_each(|v| *v /= total);
    weights
}

/// Gaussian blur. The picture is mirrored at its edges.
pub fn blur(picture: &Grid<f32>, sigma_across: f64, sigma_down: f64) -> Grid<f32> {
    let weights = |sigma: f64| -> Vec<f32> {
        bell(round(sigma * 8.0 + 1.0) as usize | 1, sigma).iter().map(|&v| v as f32).collect()
    };
    let (across, down) = (weights(sigma_across), weights(sigma_down));
    let mut wide = Grid::new(picture.height, picture.width);
    let reach = across.len() / 2;
    let mut line = vec![0f32; picture.width + 2 * reach];
    for y in 0..picture.height {
        let row = picture.row(y);
        line.iter_mut().enumerate().for_each(|(x, v)| *v = row[mirrored(x as i64 - reach as i64, row.len())]);
        let out = wide.row_mut(y);
        for (k, weight) in across.iter().enumerate() {
            out.iter_mut().zip(&line[k..]).for_each(|(out, v)| *out += v * weight);
        }
    }
    let mut out = Grid::new(picture.height, picture.width);
    let reach = down.len() / 2;
    for y in 0..picture.height {
        let out = out.row_mut(y);
        for (k, weight) in down.iter().enumerate() {
            let from = wide.row(mirrored((y + k) as i64 - reach as i64, picture.height));
            out.iter_mut().zip(from).for_each(|(out, v)| *out += v * weight);
        }
    }
    out
}

/// A place outside of the picture, mirrored at the middle of the first or last pixel.
fn mirrored(mut place: i64, count: usize) -> usize {
    let last = count as i64 - 1;
    if last == 0 {
        return 0;
    }
    while place < 0 || place > last {
        place = if place < 0 { -place } else { 2 * last - place };
    }
    place as usize
}

/// Gaussian blur of a list of numbers; outside of it there is nothing.
pub fn smooth(values: &[f64], sigma: f64) -> Vec<f64> {
    let reach = (4.0 * sigma + 0.5) as usize;
    let weights = bell(2 * reach + 1, sigma);
    (0..values.len()).map(|x| {
        let (first, last) = (x.saturating_sub(reach), (x + reach).min(values.len() - 1));
        values[first..=last].iter().zip(&weights[first + reach - x..]).map(|(v, w)| v * w).sum()
    }).collect()
}

/// The average of `size` pixels side by side; outside of the picture there is nothing.
pub fn average_across(picture: &Grid<f32>, size: usize) -> Grid<f32> {
    let reach = size / 2;
    let mut out = Grid::new(picture.height, picture.width);
    for y in 0..picture.height {
        let row = picture.row(y);
        let mut sum: f64 = row[..reach.min(row.len())].iter().map(|&v| v as f64).sum();
        for (x, out) in out.row_mut(y).iter_mut().enumerate() {
            if x + reach < row.len() {
                sum += row[x + reach] as f64;
            }
            if x > reach {
                sum -= row[x - reach - 1] as f64;
            }
            *out = (sum / size as f64) as f32;
        }
    }
    out
}

/// The middle one of the nine values around a pixel. The edge of the picture is repeated.
pub fn middle_of_nine(picture: &Grid<f32>, y: usize, x: usize) -> f32 {
    let rows = [y.saturating_sub(1), y, (y + 1).min(picture.height - 1)];
    let columns = [x.saturating_sub(1), x, (x + 1).min(picture.width - 1)];
    let mut nine: [f32; 9] = std::array::from_fn(|i| picture[(rows[i / 3], columns[i % 3])]);
    *nine.select_nth_unstable_by(4, f32::total_cmp).1
}

// ---------- connected pieces ----------
/// Column and row of the top left corner, width, height and number of pixels.
pub type Piece = [i32; 5];

/// Number the connected pieces of the marked pixels; 0 is everything else. With `corners`, pieces that only touch at
/// a corner are one. The numbers follow the same order as OpenCV's.
pub fn pieces<T: Copy>(picture: &Grid<T>, marked: impl Fn(T) -> bool, corners: bool) -> (Grid<i32>, Vec<Piece>) {
    let (height, width) = (picture.height, picture.width);
    let mut labels = Grid::<i32>::new(height, width);
    let mut parents = vec![0i32]; // of each number that was given out: the smaller number that it is connected with
    fn root(parents: &mut [i32], mut label: i32) -> i32 {
        while parents[label as usize] != label {
            parents[label as usize] = parents[parents[label as usize] as usize];
            label = parents[label as usize];
        }
        label
    }
    for y in 0..height {
        for x in 0..width {
            if !marked(picture.data[y * width + x]) {
                continue;
            }
            let mut label = 0;
            let mut meet = |other: i32| {
                if other == 0 || other == label {
                    return;
                }
                let other = root(&mut parents, other);
                if label == 0 {
                    label = other;
                } else {
                    let own = root(&mut parents, label);
                    label = own.min(other);
                    parents[own.max(other) as usize] = label;
                }
            };
            if x > 0 {
                meet(labels.data[y * width + x - 1]);
            }
            if y > 0 {
                let above = &labels.data[(y - 1) * width..y * width];
                meet(above[x]);
                if corners {
                    if x > 0 {
                        meet(above[x - 1]);
                    }
                    if x + 1 < width {
                        meet(above[x + 1]);
                    }
                }
            }
            if label == 0 {
                label = parents.len() as i32;
                parents.push(label);
            }
            labels.data[y * width + x] = label;
        }
    }
    // OpenCV looks at blocks of 2 x 2 pixels if corners count, so its first piece is the one with the first block.
    let block = if corners { 2 } else { 1 };
    let mut numbers = vec![0i32; parents.len()];
    let mut stats = vec![[0i32; 5]];
    for top in (0..height).step_by(block) {
        if corners && top + 1 < height {
            for x in (0..width).step_by(2) {
                for (y, x) in [(top, x), (top, x + 1), (top + 1, x), (top + 1, x + 1)] {
                    if x < width && labels.data[y * width + x] != 0 {
                        let own = root(&mut parents, labels.data[y * width + x]) as usize;
                        if numbers[own] == 0 {
                            numbers[own] = stats.len() as i32;
                            stats.push([0; 5]);
                        }
                    }
                }
            }
        } else {
            for x in 0..width {
                if labels.data[top * width + x] != 0 {
                    let own = root(&mut parents, labels.data[top * width + x]) as usize;
                    if numbers[own] == 0 {
                        numbers[own] = stats.len() as i32;
                        stats.push([0; 5]);
                    }
                }
            }
        }
    }
    let mut boxes = vec![[i32::MAX, i32::MAX, -1, -1, 0]; stats.len()]; // left, top, right, bottom, pixels
    for y in 0..height {
        for x in 0..width {
            let label = &mut labels.data[y * width + x];
            if *label != 0 {
                *label = numbers[root(&mut parents, *label) as usize];
            }
            let own = &mut boxes[*label as usize];
            *own = [own[0].min(x as i32), own[1].min(y as i32), own[2].max(x as i32), own[3].max(y as i32), own[4] + 1];
        }
    }
    for (stats, [left, top, right, bottom, area]) in stats.iter_mut().zip(boxes) {
        if area > 0 {
            *stats = [left, top, right - left + 1, bottom - top + 1, area];
        }
    }
    (labels, stats)
}

/// The number of the largest piece, the first one if two are equal. None if there is no piece.
pub fn largest(stats: &[Piece]) -> Option<usize> {
    (1..stats.len()).rev().max_by_key(|&label| stats[label][4])
}

// ---------- distances ----------
/// How far each marked pixel is from the nearest one that is not, about (DIST_L2 with a 5 x 5 mask).
pub fn distance_inside(solid: &Grid<u8>) -> Grid<f32> {
    const STRAIGHT: f32 = 1.0;
    const SLANTED: f32 = 1.4;
    const KNIGHT: f32 = 2.1969;
    distance_by_steps(solid, [(-1, 0, STRAIGHT), (0, -1, STRAIGHT), (-1, -1, SLANTED), (-1, 1, SLANTED),
                              (-2, -1, KNIGHT), (-2, 1, KNIGHT), (-1, -2, KNIGHT), (-1, 2, KNIGHT)])
}

/// The same with fewer steps, and less exact (DIST_L2 with a 3 x 3 mask).
pub fn distance_inside_roughly(solid: &Grid<u8>) -> Grid<f32> {
    const STRAIGHT: f32 = 0.955;
    const SLANTED: f32 = 1.3693;
    distance_by_steps(solid, [(-1, 0, STRAIGHT), (0, -1, STRAIGHT), (-1, -1, SLANTED), (-1, 1, SLANTED)])
}

/// The shortest way in steps of these kinds: rows, columns and length. The opposite steps are allowed too.
fn distance_by_steps<const N: usize>(solid: &Grid<u8>, kinds: [(isize, isize, f32); N]) -> Grid<f32> {
    const FAR: f32 = 1e6;
    // Two rows and columns of room on each side, so that no neighbour is missing.
    let width = solid.width + 4;
    let mut far = Grid::filled(solid.height + 4, width, FAR);
    let steps = |sign: isize| kinds.map(|(down, along, length)| (sign * (down * width as isize + along), length));
    let place = |y: usize, x: usize| (y + 2) * width + x + 2;
    let relax = |far: &mut [f32], at: usize, steps: &[(isize, f32); N]| {
        far[at] = steps.iter().fold(far[at], |best, &(step, length)| {
            let other = far[at.wrapping_add_signed(step)] + length;
            if other < best { other } else { best }
        });
    };
    let (forwards, backwards) = (steps(1), steps(-1));
    for y in 0..solid.height {
        for x in 0..solid.width {
            if solid.data[y * solid.width + x] == 0 {
                far.data[place(y, x)] = 0.0;
            } else {
                relax(&mut far.data, place(y, x), &forwards);
            }
        }
    }
    for y in (0..solid.height).rev() {
        for x in (0..solid.width).rev() {
            if solid.data[y * solid.width + x] != 0 {
                relax(&mut far.data, place(y, x), &backwards);
            }
        }
    }
    far.part(2, solid.height + 2, 2, solid.width + 2)
}

// ---------- moving ink ----------
/// The value between four pixels; outside of the picture there is nothing.
#[inline]
fn value_between(ink: &Grid<f32>, y: f32, x: f32) -> f32 {
    let (top, left) = (y.floor(), x.floor());
    if !(top >= -1.0 && left >= -1.0 && top < ink.height as f32 && left < ink.width as f32) {
        return 0.0;
    }
    let (low, right) = (y - top, x - left);
    let at = |y: i32, x: i32| {
        let inside = y >= 0 && x >= 0 && (y as usize) < ink.height && (x as usize) < ink.width;
        if inside { ink.data[y as usize * ink.width + x as usize] } else { 0.0 }
    };
    let (top, left) = (top as i32, left as i32);
    let (a, b) = (at(top, left), at(top, left + 1));
    let (c, d) = (at(top + 1, left), at(top + 1, left + 1));
    let above = a + right * (b - a);
    let below = c + right * (d - c);
    above + low * (below - above)
}

/// Moves each pixel (x, y) to (a x + b y + c, d x + e y + f), as cv2.warpAffine.
pub fn warp(ink: &Grid<f32>, [a, b, c, d, e, f]: [f64; 6], height: usize, width: usize) -> Grid<f32> {
    let shrink = 1.0 / (a * e - b * d);
    let (ia, ib, id, ie) = (e * shrink, -b * shrink, -d * shrink, a * shrink);
    let (ic, iff) = (-ia * c - ib * f, -id * c - ie * f);
    let mut out = Grid::new(height, width);
    for y in 0..height {
        let (row_x, row_y) = (ib as f32 * y as f32 + ic as f32, ie as f32 * y as f32 + iff as f32);
        for (x, out) in out.row_mut(y).iter_mut().enumerate() {
            *out = value_between(ink, id as f32 * x as f32 + row_y, ia as f32 * x as f32 + row_x);
        }
    }
    out
}

/// Moves each row to the right by `slant` columns for each row upwards, and all of them by `start`, as cv2.warpAffine does with
/// the same numbers. Exact also where a new pixel lies in the middle between two old ones, which `warp` is not.
pub fn shear(ink: &Grid<f32>, slant: f64, start: f64, width: usize) -> Grid<f32> {
    let mut out = Grid::new(ink.height, width);
    for y in 0..ink.height {
        let from = slant * y as f64 - start; // column of the old picture where the row begins
        let (whole, share) = (from.floor(), (from - from.floor()) as f32 as f64);
        let row = ink.row(y);
        let at = |x: i64| if x >= 0 && x < row.len() as i64 { row[x as usize] } else { 0.0 };
        let mut left = at(whole as i64);
        for (x, out) in out.row_mut(y).iter_mut().enumerate() {
            let right = at(whole as i64 + x as i64 + 1);
            *out = (left as f64 + share * (right - left) as f64) as f32;
            left = right;
        }
    }
    out
}

/// Takes each pixel from another row of its column, as cv2.remap.
pub fn move_rows(ink: &Grid<f32>, rows: &Grid<f32>) -> Grid<f32> {
    let mut out = Grid::new(ink.height, ink.width);
    for y in 0..ink.height {
        for x in 0..ink.width {
            out[(y, x)] = value_between(ink, rows[(y, x)], x as f32);
        }
    }
    out
}

// ---------- drawing. OpenCV counts in steps of 1/65536 pixel, and so does this ----------
const ONE: i64 = 65536;
type Point = (i64, i64); // column and row

fn whole(v: i64) -> i64 {
    (v + ONE / 2) >> 16
}

fn fill_row(big: &mut Grid<u8>, y: i64, left: i64, right: i64) {
    if y >= 0 && y < big.height as i64 && right >= 0 && left < big.width as i64 && left <= right {
        let (left, right) = (left.max(0) as usize, right.min(big.width as i64 - 1) as usize);
        big.row_mut(y as usize)[left..=right].fill(255);
    }
}

/// A line with a round end on both sides, as cv2.line draws it with a pen wider than one pixel.
pub fn thick_line(big: &mut Grid<u8>, from: Point, to: Point, pen: i64) {
    let (dx, dy) = ((from.0 - to.0) as f64, (to.1 - from.1) as f64);
    let length = (dx * dx + dy * dy).sqrt();
    let radius = pen * ONE / 2;
    if length > 0.0 {
        let reach = (radius + (pen & 1) * ONE / 2) as f64 / length;
        let side = (round(dy * reach), round(dx * reach));
        let (a, b) = ((from.0 * ONE, from.1 * ONE), (to.0 * ONE, to.1 * ONE));
        fill_box(big, [(a.0 + side.0, a.1 + side.1), (a.0 - side.0, a.1 - side.1),
                       (b.0 - side.0, b.1 - side.1), (b.0 + side.0, b.1 + side.1)]);
    }
    disc(big, from, whole(radius));
    disc(big, to, whole(radius));
}

/// A filled circle, as cv2.circle draws it.
pub fn disc(big: &mut Grid<u8>, (x, y): Point, radius: i64) {
    let (mut error, mut dx, mut dy, mut plus, mut minus) = (0, radius, 0, 1, 2 * radius - 1);
    while dx >= dy {
        fill_row(big, y - dy, x - dx, x + dx);
        fill_row(big, y + dy, x - dx, x + dx);
        fill_row(big, y - dx, x - dy, x + dy);
        fill_row(big, y + dx, x - dy, x + dy);
        dy += 1;
        error += plus;
        plus += 2;
        if error > 0 {
            error -= minus;
            dx -= 1;
            minus -= 2;
        }
    }
}

/// FillConvexPoly of OpenCV: the outline, then row by row between the left and the right side.
fn fill_box(big: &mut Grid<u8>, corners: [Point; 4]) {
    for i in 0..4 {
        thin_line(big, corners[(i + 3) % 4], corners[i]);
    }
    let top = (0..4).min_by_key(|&i| corners[i].1).unwrap();
    let last = whole(corners.iter().map(|c| c.1).max().unwrap()).min(big.height as i64 - 1);
    let mut y = whole(corners[top].1);
    struct Side { corner: usize, step: usize, x: i64, slope: i64, end: i64 }
    let mut sides = [1, 3].map(|step| Side { corner: top, step, x: -ONE, slope: 0, end: y });
    let mut edges = 4i32;
    while y <= last {
        for side in &mut sides {
            if y < side.end {
                continue;
            }
            let (mut from, mut to) = (side.corner, (side.corner + side.step) % 4);
            while edges > 0 {
                edges -= 1;
                let end = whole(corners[to].1);
                if end > y {
                    side.x = corners[from].0;
                    side.slope = ((corners[to].0 - side.x) * 2 + (end - y)) / (2 * (end - y));
                    side.end = end;
                    side.corner = to;
                    break;
                }
                (from, to) = (to, (to + side.step) % 4);
                if edges == 0 {
                    edges = -1;
                }
            }
        }
        if edges < 0 {
            break;
        }
        let (left, right) = (sides[0].x.min(sides[1].x), sides[0].x.max(sides[1].x));
        fill_row(big, y, whole(left), whole(right));
        sides.iter_mut().for_each(|side| side.x += side.slope);
        y += 1;
    }
}

/// Line2 of OpenCV: one pixel wide, between two points that lie between pixels.
fn thin_line(big: &mut Grid<u8>, mut from: Point, mut to: Point) {
    let (across, down) = ((to.0 - from.0).abs(), (to.1 - from.1).abs());
    let flat = across > down;
    if if flat { to.0 < from.0 } else { to.1 < from.1 } {
        (from, to) = (to, from);
    }
    fill_row(big, whole(to.1), whole(to.0), whole(to.0));
    if flat {
        let (slope, first) = ((to.1 - from.1) * ONE / (across | 1), whole(from.0));
        for k in 0..=(to.0 - from.0) >> 16 {
            fill_row(big, (from.1 + ONE / 2 + k * slope) >> 16, first + k, first + k);
        }
    } else {
        let (slope, first) = ((to.0 - from.0) * ONE / (down | 1), whole(from.1));
        for k in 0..=(to.1 - from.1) >> 16 {
            let x = (from.0 + ONE / 2 + k * slope) >> 16;
            fill_row(big, first + k, x, x);
        }
    }
}

// ---------- shapes ----------
/// Shorter side of the smallest box, turned in any way, around these points (column, row).
pub fn narrow_side(points: &[(i32, i32)]) -> f64 {
    let hull = hull(points);
    if hull.len() < 3 {
        return 0.0;
    }
    let mut best = (f64::INFINITY, 0.0);
    for (i, &a) in hull.iter().enumerate() {
        let b = hull[(i + 1) % hull.len()];
        let (dx, dy) = ((b.0 - a.0) as f64, (b.1 - a.1) as f64);
        let length = dx.hypot(dy);
        let along = hull.iter().map(|p| ((p.0 - a.0) as f64 * dx + (p.1 - a.1) as f64 * dy) / length);
        let aside = hull.iter().map(|p| ((p.0 - a.0) as f64 * dy - (p.1 - a.1) as f64 * dx) / length);
        let spread = |some: &mut dyn Iterator<Item = f64>| {
            let (low, high) = some.fold((f64::MAX, f64::MIN), |(low, high), v| (low.min(v), high.max(v)));
            high - low
        };
        let (long, wide) = (spread(&mut along.into_iter()), spread(&mut aside.into_iter()));
        if long * wide < best.0 {
            best = (long * wide, long.min(wide));
        }
    }
    best.1
}

/// The corners of the tightest rubber band around the points.
fn hull(points: &[(i32, i32)]) -> Vec<(i32, i32)> {
    let mut points = points.to_vec();
    points.sort_unstable();
    points.dedup();
    let mut hull: Vec<(i32, i32)> = Vec::new();
    let turn = |a: (i32, i32), b: (i32, i32), c: (i32, i32)| {
        (b.0 - a.0) as i64 * (c.1 - a.1) as i64 - (b.1 - a.1) as i64 * (c.0 - a.0) as i64
    };
    for pass in 0..2 {
        let start = hull.len();
        for &point in &points {
            while hull.len() >= start + 2 && turn(hull[hull.len() - 2], hull[hull.len() - 1], point) <= 0 {
                hull.pop();
            }
            hull.push(point);
        }
        hull.pop();
        if pass == 0 {
            points.reverse();
        }
    }
    hull
}

/// The grey level that parts the bytes best into two groups (THRESH_OTSU), from how often each of them occurs.
pub fn best_split(counts: &[u64; 256]) -> u8 {
    let scale = 1.0 / counts.iter().sum::<u64>() as f64;
    let mean: f64 = counts.iter().enumerate().map(|(i, &n)| i as f64 * n as f64).sum::<f64>() * scale;
    let (mut first_mean, mut first, mut most, mut best) = (0.0, 0.0, 0.0, 0);
    for (i, &n) in counts.iter().enumerate() {
        let share = n as f64 * scale;
        first_mean *= first;
        first += share;
        let second = 1.0 - first;
        if first.min(second) < f32::EPSILON as f64 || first.max(second) > 1.0 - f32::EPSILON as f64 {
            continue;
        }
        first_mean = (first_mean + i as f64 * share) / first;
        let second_mean = (mean - first * first_mean) / second;
        let spread = first * second * (first_mean - second_mean).powi(2);
        if spread > most {
            (most, best) = (spread, i as u8);
        }
    }
    best
}
