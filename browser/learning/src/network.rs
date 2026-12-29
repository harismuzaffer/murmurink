//! The network that reads a line of handwriting: khatt/handwriting/convert.py once more. Convolutions look at the
//! picture, then a transformer looks along the line. One row of letter scores comes out per four picture columns.
//!
//! Pictures are stored with all channels of a pixel together.

use crate::kernel::{Bands, Shared, Weight, multiply, multiply_alone};
use crate::threads::for_each;

pub const HEIGHT: usize = 96;
const STAGES: [(usize, usize, usize); 4] = [(1, 32, 2), (32, 64, 2), (64, 128, 1), (128, 256, 1)]; // channels in and out, columns per step
const SIZE: usize = 512;
const WIDE: usize = 4 * SIZE;
const LAYERS: usize = 6;
const HEADS: usize = 8;
const HEAD: usize = SIZE / HEADS;
const TOGETHER: usize = 32; // picture columns whose surroundings are copied at once

pub struct Network {
    stages: Vec<[Linear; 2]>,
    projection: Linear,
    first: Scale,
    layers: Vec<Layer>,
    last: Scale,
    classifier: Linear,
    pub classes: usize,
}

struct Linear {
    table: Bands<'static, u16>, // where JavaScript put the file, because a copy would take 40 MB more
    bias: Vec<f32>,
}

struct Scale {
    weight: Vec<f32>,
    bias: Vec<f32>,
}

struct Layer {
    before: Scale,
    mix: Linear, // query, key and value side by side
    out: Linear,
    before_wide: Scale,
    widen: Linear,
    narrow: Linear,
}

/// Hands out the weights in the order in which browser/learning/build.py wrote them.
struct Weights(&'static [u16]);

impl Weights {
    fn take(&mut self, count: usize) -> Option<&'static [u16]> {
        let (now, rest) = self.0.split_at_checked(count)?;
        self.0 = rest;
        Some(now)
    }

    fn numbers(&mut self, count: usize) -> Option<Vec<f32>> {
        let mut wide = vec![0f32; count];
        u16::widen_into(self.take(count)?, &mut wide);
        Some(wide)
    }

    fn linear(&mut self, from: usize, to: usize) -> Option<Linear> {
        let numbers = self.take(to.next_multiple_of(crate::kernel::WIDE) * from)?;
        Some(Linear { table: Bands { numbers, from, to }, bias: self.numbers(to)? })
    }

    fn scale(&mut self) -> Option<Scale> {
        Some(Scale { weight: self.numbers(SIZE)?, bias: self.numbers(SIZE)? })
    }

    fn layer(&mut self) -> Option<Layer> {
        Some(Layer {
            before: self.scale()?,
            mix: self.linear(SIZE, 3 * SIZE)?,
            out: self.linear(SIZE, SIZE)?,
            before_wide: self.scale()?,
            widen: self.linear(SIZE, WIDE)?,
            narrow: self.linear(WIDE, SIZE)?,
        })
    }
}

impl Linear {
    /// Every row of `x` times the weights, plus the bias.
    fn apply(&self, x: &[f32]) -> Vec<f32> {
        let mut out = self.bias.repeat(x.len() / self.table.from);
        multiply(x, &self.table, &mut out);
        out
    }
}

impl Scale {
    /// Brings each row to mean 0 and spread 1, then to the learned scale.
    fn apply(&self, x: &[f32]) -> Vec<f32> {
        let mut out = x.to_vec();
        for row in out.chunks_exact_mut(SIZE) {
            let mean = row.iter().map(|&v| v as f64).sum::<f64>() / SIZE as f64;
            let spread = row.iter().map(|&v| (v as f64 - mean).powi(2)).sum::<f64>() / SIZE as f64;
            let (mean, shrink) = (mean as f32, (1.0 / (spread + 1e-5).sqrt()) as f32);
            for ((v, weight), bias) in row.iter_mut().zip(&self.weight).zip(&self.bias) {
                *v = (*v - mean) * shrink * weight + bias;
            }
        }
        out
    }
}

struct Picture {
    pixels: Vec<f32>,
    height: usize,
    width: usize,
    channels: usize,
}

/// One convolution with 3 x 3 pixels, whose stride is `down` rows and `along` columns.
fn convolve(picture: &Picture, linear: &Linear, down: usize, along: usize) -> Picture {
    let &Picture { height, width, channels, .. } = picture;
    let (rows, columns, to) = (height.div_ceil(down), width.div_ceil(along), linear.table.to);
    let mut pixels = vec![0f32; rows * columns * to];
    let out = Shared(pixels.as_mut_ptr());
    for_each(rows, &|row| {
        // SAFETY: each share writes its own row.
        let out = unsafe { out.part(row * columns * to, columns * to) };
        let mut around = vec![0f32; TOGETHER * 9 * channels];
        for (part, out) in out.chunks_mut(TOGETHER * to).enumerate() {
            let count = out.len() / to;
            let around = &mut around[..count * 9 * channels];
            around.fill(0.0);
            for (k, around) in around.chunks_exact_mut(9 * channels).enumerate() {
                let column = (part * TOGETHER + k) * along;
                let (left, right) = (column.max(1) - 1, (column + 2).min(width));
                for (y, line) in around.chunks_exact_mut(3 * channels).enumerate() {
                    let Some(y) = (row * down + y).checked_sub(1).filter(|&y| y < height) else { continue };
                    let from = &picture.pixels[(y * width + left) * channels..(y * width + right) * channels];
                    line[(left + 1 - column) * channels..][..from.len()].copy_from_slice(from);
                }
            }
            out.chunks_exact_mut(to).for_each(|pixel| pixel.copy_from_slice(&linear.bias));
            multiply_alone(around, &linear.table, out);
            out.iter_mut().for_each(|v| *v = gelu(*v));
        }
    });
    Picture { pixels, height: rows, width: columns, channels: to }
}

impl Layer {
    fn apply(&self, x: &mut [f32]) {
        let mixed = self.mix.apply(&self.before.apply(x));
        let seen = look_around(&mixed);
        drop(mixed);
        add(x, &self.out.apply(&seen));
        let mut wide = self.widen.apply(&self.before_wide.apply(x));
        wide.iter_mut().for_each(|v| *v = gelu(*v));
        add(x, &self.narrow.apply(&wide));
    }
}

fn add(x: &mut [f32], more: &[f32]) {
    x.iter_mut().zip(more).for_each(|(x, more)| *x += more);
}

/// Every step looks at all the others: the average of their values, weighted by how well key and query agree.
fn look_around(mixed: &[f32]) -> Vec<f32> {
    let rows = mixed.len() / (3 * SIZE);
    let mut out = vec![0f32; rows * SIZE];
    let shared = Shared(out.as_mut_ptr());
    for_each(HEADS, &|head| {
        let part = |which: usize| {
            mixed.chunks_exact(3 * SIZE).flat_map(move |row| &row[which * SIZE + head * HEAD..][..HEAD]).copied()
        };
        let queries: Vec<f32> = part(0).collect();
        let keys = in_bands(&part(1).collect::<Vec<_>>(), rows, HEAD);
        let keys = Bands { numbers: &keys, from: HEAD, to: rows };
        let values: Vec<f32> = part(2).collect();
        let values = in_bands(&turned(&values, HEAD), HEAD, rows);
        let values = Bands { numbers: &values, from: rows, to: HEAD };
        // Some rows at a time: for a long line, the whole table would be large.
        for (number, queries) in queries.chunks(TOGETHER * HEAD).enumerate() {
            let count = queries.len() / HEAD;
            let mut likeness = vec![0f32; count * rows];
            multiply_alone(queries, &keys, &mut likeness);
            likeness.chunks_exact_mut(rows).for_each(to_shares);
            let mut seen = vec![0f32; count * HEAD];
            multiply_alone(&likeness, &values, &mut seen);
            for (k, seen) in seen.chunks_exact(HEAD).enumerate() {
                // SAFETY: each head has its own columns.
                unsafe { shared.part((number * TOGETHER + k) * SIZE + head * HEAD, HEAD) }.copy_from_slice(seen);
            }
        }
    });
    out
}

/// Rows and columns exchanged.
fn turned(table: &[f32], columns: usize) -> Vec<f32> {
    let rows = table.len() / columns;
    (0..table.len()).map(|i| table[i % rows * columns + i / rows]).collect()
}

/// A table of `to` rows and `from` columns in the form that the multiplication needs.
fn in_bands(table: &[f32], to: usize, from: usize) -> Vec<f32> {
    const WIDE: usize = crate::kernel::WIDE;
    let mut numbers = vec![0f32; to.next_multiple_of(WIDE) * from];
    for (row, line) in table.chunks_exact(from).enumerate() {
        let start = row / WIDE * WIDE * from + row % WIDE;
        line.iter().enumerate().for_each(|(column, v)| numbers[start + column * WIDE] = *v);
    }
    numbers
}

/// Softmax of the likeness, scaled by the size of a head.
fn to_shares(likeness: &mut [f32]) {
    let scale = 1.0 / (HEAD as f32).sqrt();
    let most = likeness.iter().fold(f32::MIN, |most, &v| if v > most { v } else { most });
    likeness.iter_mut().for_each(|v| *v = exp((*v - most) * scale));
    let total: f32 = likeness.iter().sum();
    likeness.iter_mut().for_each(|v| *v /= total);
}

/// e^x for x <= 0, in steps that the compiler can do for several numbers at once. Relative error below 2e-7.
#[inline(always)]
fn exp(x: f32) -> f32 {
    let x = if x > -87.0 { x } else { -87.0 };
    let whole = (x * std::f32::consts::LOG2_E - 0.5) as i32; // rounds, because x is never positive
    let rest = x - whole as f32 * 0.693_359_4 + whole as f32 * 2.121_944_4e-4;
    let series = 1.0 + rest * (1.0 + rest * (0.5 + rest * (0.166_666_67 + rest * (0.041_666_67
        + rest * (0.008_333_333 + rest * 0.001_388_889)))));
    series * f32::from_bits(((whole + 127) as u32) << 23)
}

/// x times the normal distribution up to x. The formula for the distribution is 7.1.26 of Abramowitz and Stegun.
#[inline(always)]
fn gelu(x: f32) -> f32 {
    let size = x.abs() * std::f32::consts::FRAC_1_SQRT_2;
    let t = 1.0 / (1.0 + 0.327_591_1 * size);
    let series = t * (0.254_829_6 + t * (-0.284_496_72 + t * (1.421_413_7 + t * (-1.453_152 + t * 1.061_405_4))));
    let tail = series * exp(-size * size) / 2.0;
    x * if x > 0.0 { 1.0 - tail } else { tail }
}

impl Network {
    /// None if the number of weights is not exactly right.
    pub fn new(weights: &'static [u16], classes: usize) -> Option<Network> {
        let mut weights = Weights(weights);
        let network = Network {
            stages: STAGES.iter().map(|&(from, to, _)| Some([weights.linear(9 * from, to)?, weights.linear(9 * to, to)?]))
                .collect::<Option<_>>()?,
            projection: weights.linear(STAGES[3].1, SIZE)?,
            first: weights.scale()?,
            layers: (0..LAYERS).map(|_| weights.layer()).collect::<Option<_>>()?,
            last: weights.scale()?,
            classifier: weights.linear(SIZE, classes)?,
            classes,
        };
        weights.0.is_empty().then_some(network)
    }

    /// Log-probabilities of a line that is `HEIGHT` rows high: one row per step, from left to right.
    ///
    /// `writing` is the number of columns that hold writing. The rest is padding, which no step looks at.
    pub fn scores(&self, line: Vec<f32>, writing: usize) -> Vec<f32> {
        let mut picture = Picture { width: line.len() / HEIGHT, pixels: line, height: HEIGHT, channels: 1 };
        for ([first, second], (_, _, along)) in self.stages.iter().zip(STAGES) {
            picture = convolve(&picture, first, 2, along);
            picture = convolve(&picture, second, 1, 1);
        }
        let steps = writing.div_ceil(4);
        let channels = picture.channels;
        let mut sequence = vec![0f32; steps * channels];
        for line in picture.pixels.chunks_exact(picture.width * channels) {
            add(&mut sequence, line);
        }
        sequence.iter_mut().for_each(|v| *v /= picture.height as f32);
        drop(picture);
        let mut x = self.first.apply(&self.projection.apply(&sequence));
        add_places(&mut x);
        self.layers.iter().for_each(|layer| layer.apply(&mut x));
        let mut scores = self.classifier.apply(&self.last.apply(&x));
        scores.chunks_exact_mut(self.classes).for_each(to_logarithms);
        scores
    }
}

/// Waves of different length, by which the transformer knows where each step is.
fn add_places(x: &mut [f32]) {
    for (step, row) in x.chunks_exact_mut(SIZE).enumerate() {
        for (k, pair) in row.chunks_exact_mut(2).enumerate() {
            let speed = ((2 * k) as f32 * (-(10000f64.ln()) / SIZE as f64) as f32).exp();
            let (sine, cosine) = (step as f32 * speed).sin_cos();
            pair[0] += sine;
            pair[1] += cosine;
        }
    }
}

fn to_logarithms(scores: &mut [f32]) {
    let most = scores.iter().copied().fold(f32::MIN, f32::max);
    let total: f32 = scores.iter().map(|v| (v - most).exp()).sum();
    scores.iter_mut().for_each(|v| *v = *v - most - total.ln());
}
