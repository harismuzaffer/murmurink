//! Runs the networks that read a line of handwriting. What a network does stands in its file, step by step, so that one
//! program reads every language. browser/learning/networks.py writes these files, and its first lines describe them.
//!
//! Pictures are stored with all channels of a pixel together. A sequence is a picture with one row.

use crate::kernel::{Bands, Shared, WIDE, Weight, multiply, multiply_alone};
use crate::threads::for_each;

const NAME: &str = "khatt-network 1";
const TOGETHER: usize = 32; // picture columns whose surroundings are copied at once

/// A network as its file describes it. Each step makes one picture from pictures that are there already.
pub struct Network {
    steps: Vec<Step>,
    pub classes: usize,
}

struct Step {
    work: Work,
    from: Vec<usize>, // which pictures: 0 is the line, k what step k made
    done_with: Vec<usize>, // pictures that no later step needs
}

enum Work {
    Convolve(Table, Window, Curve),
    /// A convolution of each channel by itself.
    Filter(Filter, Window),
    Norm(Norm),
    Bend(Curve),
    /// The first half of the channels, let through as far as the second half says.
    Gate,
    /// Every step of a sequence looks at all the others, with this many heads.
    Look(usize),
    Add,
    Times,
    /// The channels of one picture after those of the other.
    Beside,
    Highest(Window),
    Average(Window),
    /// The average of all pixels.
    Whole,
    /// The average of all rows.
    Rows,
    /// Keeps the steps with writing: one for this many columns of the line. The rest is padding, which nothing looks at.
    Writing(usize),
    /// Adds waves of different length, by which the network knows where each step is.
    Places,
}

/// What each number becomes after a step.
#[derive(Clone, Copy)]
enum Curve { None, Relu, Gelu, Swish, HardSigmoid }

/// The part of a picture that one result is made of.
#[derive(Clone, Copy)]
struct Window {
    high: usize,
    wide: usize,
    down: usize, // rows from one result to the next
    along: usize,
    top: usize, // empty rows and columns around the picture
    left: usize,
    bottom: usize,
    right: usize,
}

struct Table {
    weights: Weights,
    from: usize,
    to: usize,
    bias: Vec<f32>,
}

/// Where JavaScript put the file, because a copy would take as much memory again.
enum Weights {
    Half(&'static [u16]),
    /// With the size of one step for each row of the table.
    Bytes(&'static [i8], Vec<f32>),
}

struct Filter {
    weights: Vec<f32>, // for each place of the window, those of all channels
    bias: Vec<f32>,
}

struct Norm {
    weight: Vec<f32>,
    bias: Vec<f32>,
    least: f64, // added to the spread, so that it is never 0
}

#[derive(Default)]
struct Picture {
    pixels: Vec<f32>,
    height: usize,
    width: usize,
    channels: usize,
}

// ---------- reading the file ----------
/// Hands out the weights in the order of the steps.
struct Source {
    rest: &'static [u16],
    in_bytes: bool,
}

impl Source {
    fn take(&mut self, count: usize) -> Option<&'static [u16]> {
        let (now, rest) = self.rest.split_at_checked(count)?;
        self.rest = rest;
        Some(now)
    }

    fn numbers(&mut self, count: usize) -> Option<Vec<f32>> {
        let mut wide = vec![0f32; count];
        u16::widen_into(self.take(count)?, &[], &mut wide);
        Some(wide)
    }

    fn table(&mut self, from: usize, to: usize) -> Option<Table> {
        let rows = to.next_multiple_of(WIDE);
        let weights = if self.in_bytes {
            let steps = self.numbers(rows)?.iter().map(|most| most / 127.0).collect();
            let bytes = self.take(rows * from / 2)?; // a whole number, because WIDE is even
            // SAFETY: any byte is an i8, and there are two of them in each number.
            Weights::Bytes(unsafe { std::slice::from_raw_parts(bytes.as_ptr().cast(), 2 * bytes.len()) }, steps)
        } else {
            Weights::Half(self.take(rows * from)?)
        };
        Some(Table { weights, from, to, bias: self.numbers(to)? })
    }
}

/// The words of a line of the description, one after the other.
struct Words<'a>(std::str::SplitWhitespace<'a>);

impl Words<'_> {
    fn number<T: std::str::FromStr>(&mut self) -> Option<T> {
        self.0.next()?.parse().ok()
    }

    /// A number that something is divided by or counted in.
    fn size(&mut self) -> Option<usize> {
        self.number().filter(|&size| size > 0)
    }

    fn window(&mut self) -> Option<Window> {
        Some(Window {
            high: self.size()?, wide: self.size()?, down: self.size()?, along: self.size()?,
            top: self.number()?, left: self.number()?, bottom: self.number()?, right: self.number()?,
        })
    }

    fn curve(&mut self) -> Option<Curve> {
        Some(match self.0.next()? {
            "-" => Curve::None,
            "relu" => Curve::Relu,
            "gelu" => Curve::Gelu,
            "swish" => Curve::Swish,
            "hard-sigmoid" => Curve::HardSigmoid,
            _ => return None,
        })
    }
}

impl Network {
    /// None if the file is damaged, or of a newer program.
    pub fn new(file: &'static [u16]) -> Option<Network> {
        // SAFETY: every number is two bytes.
        let bytes = unsafe { std::slice::from_raw_parts(file.as_ptr().cast::<u8>(), 2 * file.len()) };
        let end = bytes.windows(2).position(|two| two == b"\n\n")? + 2;
        let mut lines = std::str::from_utf8(&bytes[..end]).ok()?.lines();
        let kind = lines.next()?.strip_prefix(NAME)?.trim();
        let in_bytes = match kind { "half" => false, "bytes" => true, _ => return None };
        let mut source = Source { rest: file.get(end.div_ceil(2)..)?, in_bytes };
        let mut channels = vec![1]; // of each picture
        let mut steps = Vec::new();
        for line in lines.filter(|line| !line.is_empty()) {
            let (step, made) = read_step(Words(line.split_whitespace()), &channels, &mut source)?;
            steps.push(step);
            channels.push(made);
        }
        for number in 0..steps.len() {
            let later = |picture: &usize| steps[number + 1..].iter().any(|step: &Step| step.from.contains(picture));
            let done_with = steps[number].from.iter().copied().filter(|picture| !later(picture)).collect();
            steps[number].done_with = done_with;
        }
        (source.rest.is_empty() && !steps.is_empty()).then_some(Network { steps, classes: channels[channels.len() - 1] })
    }

    /// Log-probabilities of a line, which is `height` rows: one row per step, from left to right.
    ///
    /// `writing` is the number of columns that hold writing, if the rest is padding.
    pub fn scores(&self, line: Vec<f32>, height: usize, writing: usize) -> Vec<f32> {
        let mut pictures = vec![Picture { width: line.len() / height, pixels: line, height, channels: 1 }];
        for step in &self.steps {
            // A picture that is needed no more may be changed in its place, which saves the memory for another one.
            let first = step.from[0];
            let picture = if step.done_with.contains(&first) { std::mem::take(&mut pictures[first]) } else { pictures[first].copy() };
            let made = step.work.run(picture, step.from.get(1).map(|&second| &pictures[second]), writing);
            step.done_with.iter().for_each(|&done| pictures[done] = Picture::default());
            pictures.push(made);
        }
        let mut scores = pictures.pop().unwrap_or_default().pixels;
        scores.chunks_exact_mut(self.classes).for_each(to_logarithms);
        scores
    }
}

/// One line of the description. Also returns how many channels its picture has.
fn read_step(mut words: Words, channels: &[usize], source: &mut Source) -> Option<(Step, usize)> {
    let name = words.0.next()?;
    let count = if matches!(name, "add" | "times" | "beside") { 2 } else { 1 };
    let from = (0..count).map(|_| words.number().filter(|&number| number < channels.len())).collect::<Option<Vec<usize>>>()?;
    let own = channels[from[0]];
    let mut made = own;
    let work = match name {
        "convolve" => {
            made = words.size()?;
            let window = words.window()?;
            Work::Convolve(source.table(window.high * window.wide * own, made)?, window, words.curve()?)
        }
        "filter" => {
            let window = words.window()?;
            Work::Filter(Filter { weights: source.numbers(window.high * window.wide * own)?, bias: source.numbers(own)? }, window)
        }
        "norm" => Work::Norm(Norm { least: words.number()?, weight: source.numbers(own)?, bias: source.numbers(own)? }),
        "curve" => Work::Bend(words.curve()?),
        "gate" => {
            made = own / 2;
            Work::Gate
        }
        "look" => {
            made = own / 3; // query, key and value side by side
            Work::Look(words.size().filter(|heads| made % heads == 0)?)
        }
        "add" => Work::Add,
        "times" => Work::Times,
        "beside" => {
            made += channels[from[1]];
            Work::Beside
        }
        "highest" => Work::Highest(words.window()?),
        "average" => Work::Average(words.window()?),
        "whole" => Work::Whole,
        "rows" => Work::Rows,
        "writing" => Work::Writing(words.size()?),
        "places" => Work::Places,
        _ => return None,
    };
    if words.0.next().is_some() || matches!(work, Work::Add | Work::Times) && own != channels[from[1]] {
        return None;
    }
    Some((Step { work, from, done_with: Vec::new() }, made))
}

// ---------- the steps ----------
impl Work {
    fn run(&self, mut picture: Picture, other: Option<&Picture>, writing: usize) -> Picture {
        match (self, other) {
            (Work::Convolve(table, window, curve), _) => table.convolve(&picture, window, *curve),
            (Work::Filter(filter, window), _) => filter.apply(&picture, window),
            (Work::Norm(norm), _) => {
                norm.apply(&mut picture.pixels);
                picture
            }
            (Work::Bend(curve), _) => {
                curve.apply(&mut picture.pixels);
                picture
            }
            (Work::Gate, _) => gate(&picture),
            (Work::Look(heads), _) => look_around(&picture, *heads),
            (Work::Add, Some(other)) => {
                picture.pixels.iter_mut().zip(&other.pixels).for_each(|(x, more)| *x += more);
                picture
            }
            (Work::Times, Some(other)) => { // `other` has one pixel
                for pixel in picture.pixels.chunks_exact_mut(picture.channels) {
                    pixel.iter_mut().zip(&other.pixels).for_each(|(x, share)| *x *= share);
                }
                picture
            }
            (Work::Beside, Some(other)) => {
                let channels = picture.channels + other.channels;
                let pixels = picture.pixels.chunks_exact(picture.channels).zip(other.pixels.chunks_exact(other.channels))
                    .flat_map(|(one, two)| one.iter().chain(two)).copied().collect();
                Picture { pixels, channels, ..picture }
            }
            (Work::Highest(window), _) => picture.gathered(window, f32::MIN, |most, v| if v > most { v } else { most }, |_| 1.0),
            (Work::Average(window), _) => picture.gathered(window, 0.0, |sum, v| sum + v, |count| count as f32),
            (Work::Whole, _) => picture.rows().turned().rows(),
            (Work::Rows, _) => picture.rows(),
            (Work::Writing(columns), _) => {
                picture.width = writing.div_ceil(*columns);
                picture.pixels.truncate(picture.width * picture.channels);
                picture
            }
            (Work::Places, _) => {
                add_places(&mut picture);
                picture
            }
            (_, None) => unreachable!("read_step gives two pictures to each step that needs them"),
        }
    }
}

impl Picture {
    fn copy(&self) -> Picture {
        Picture { pixels: self.pixels.clone(), ..*self }
    }

    /// The average of all rows.
    fn rows(&self) -> Picture {
        let mut pixels = vec![0f32; self.width * self.channels];
        for row in self.pixels.chunks_exact(self.width * self.channels) {
            pixels.iter_mut().zip(row).for_each(|(sum, v)| *sum += v);
        }
        pixels.iter_mut().for_each(|v| *v /= self.height as f32);
        Picture { pixels, height: 1, ..*self }
    }

    /// A sequence as a column.
    fn turned(self) -> Picture {
        Picture { height: self.width, width: self.height, ..self }
    }

    /// One number from all those in each window, without the empty border.
    fn gathered(&self, window: &Window, start: f32, join: impl Fn(f32, f32) -> f32, divisor: impl Fn(usize) -> f32) -> Picture {
        let mut out = window.empty(self, self.channels);
        for (place, pixel) in out.pixels.chunks_exact_mut(self.channels).enumerate() {
            pixel.fill(start);
            let mut count = 0;
            window.each(self, place / out.width, place % out.width, |_, from| {
                pixel.iter_mut().zip(from).for_each(|(sum, &v)| *sum = join(*sum, v));
                count += 1;
            });
            let divisor = divisor(count);
            pixel.iter_mut().for_each(|v| *v /= divisor);
        }
        out
    }
}

impl Window {
    /// An empty picture of the size that results have.
    fn empty(&self, picture: &Picture, channels: usize) -> Picture {
        let count = |size: usize, around: usize, own: usize, step: usize| (size + around + step).saturating_sub(own) / step;
        let height = count(picture.height, self.top + self.bottom, self.high, self.down);
        let width = count(picture.width, self.left + self.right, self.wide, self.along);
        Picture { pixels: vec![0f32; height * width * channels], height, width, channels }
    }

    /// Calls `use_pixel` with the place in the window and the channels of each pixel that is there.
    #[inline(always)]
    fn each(&self, picture: &Picture, row: usize, column: usize, mut use_pixel: impl FnMut(usize, &[f32])) {
        for y in 0..self.high {
            let Some(line) = (row * self.down + y).checked_sub(self.top).filter(|&line| line < picture.height) else { continue };
            for x in 0..self.wide {
                let Some(place) = (column * self.along + x).checked_sub(self.left).filter(|&place| place < picture.width) else { continue };
                use_pixel(y * self.wide + x, &picture.pixels[(line * picture.width + place) * picture.channels..][..picture.channels]);
            }
        }
    }
}

impl Table {
    fn multiply(&self, input: &[f32], out: &mut [f32], alone: bool) {
        let &Table { from, to, .. } = self;
        match &self.weights {
            Weights::Half(numbers) => product(input, &Bands { numbers, scales: &[], from, to }, out, alone),
            Weights::Bytes(numbers, scales) => product(input, &Bands { numbers, scales, from, to }, out, alone),
        }
    }

    fn convolve(&self, picture: &Picture, window: &Window, curve: Curve) -> Picture {
        let mut made = window.empty(picture, self.to);
        if picture.height == 1 && window.high * window.wide * window.along == 1 {
            // Whole rows of the table are shared out, because then each of its numbers is widened only once.
            made.pixels.chunks_exact_mut(self.to).for_each(|pixel| pixel.copy_from_slice(&self.bias));
            self.multiply(&picture.pixels, &mut made.pixels, false);
            curve.apply(&mut made.pixels);
            return made;
        }
        let (columns, to) = (made.width, self.to);
        let parts = columns.div_ceil(TOGETHER);
        let out = Shared(made.pixels.as_mut_ptr());
        for_each(made.height * parts, &|share| {
            let (row, first) = (share / parts, share % parts * TOGETHER);
            let start = (row * columns + first) * to;
            // SAFETY: each share writes its own pixels.
            let out = unsafe { out.part(start, TOGETHER.min(columns - first) * to) };
            let mut around = vec![0f32; out.len() / to * self.from];
            for (k, around) in around.chunks_exact_mut(self.from).enumerate() {
                window.copy_around(picture, row, first + k, around);
            }
            out.chunks_exact_mut(to).for_each(|pixel| pixel.copy_from_slice(&self.bias));
            self.multiply(&around, out, true);
            curve.apply(out);
        });
        made
    }
}

fn product<T: Weight>(input: &[f32], table: &Bands<'_, T>, out: &mut [f32], alone: bool) {
    if alone { multiply_alone(input, table, out) } else { multiply(input, table, out) }
}

impl Window {
    /// Copies what the window shows at a place. What lies outside the picture stays as it is.
    fn copy_around(&self, picture: &Picture, row: usize, column: usize, around: &mut [f32]) {
        let &Picture { height, width, channels, .. } = picture;
        let start = column * self.along; // in columns of the picture with its empty border
        let (left, right) = (start.max(self.left), (start + self.wide).min(width + self.left));
        for (y, line) in around.chunks_exact_mut(self.wide * channels).enumerate() {
            let Some(y) = (row * self.down + y).checked_sub(self.top).filter(|&y| y < height) else { continue };
            if left < right {
                let from = &picture.pixels[(y * width + left - self.left) * channels..][..(right - left) * channels];
                line[(left - start) * channels..][..from.len()].copy_from_slice(from);
            }
        }
    }
}

impl Filter {
    fn apply(&self, picture: &Picture, window: &Window) -> Picture {
        let channels = picture.channels;
        let mut made = window.empty(picture, channels);
        let columns = made.width;
        let parts = columns.div_ceil(TOGETHER);
        let out = Shared(made.pixels.as_mut_ptr());
        for_each(made.height * parts, &|share| {
            let (row, first) = (share / parts, share % parts * TOGETHER);
            let start = (row * columns + first) * channels;
            // SAFETY: each share writes its own pixels.
            let out = unsafe { out.part(start, TOGETHER.min(columns - first) * channels) };
            for (k, pixel) in out.chunks_exact_mut(channels).enumerate() {
                pixel.copy_from_slice(&self.bias);
                window.each(picture, row, first + k, |place, from| {
                    let weights = &self.weights[place * channels..][..channels];
                    pixel.iter_mut().zip(from).zip(weights).for_each(|((sum, v), weight)| *sum += v * weight);
                });
            }
        });
        made
    }
}

impl Norm {
    /// Brings each pixel to mean 0 and spread 1, then to the learned scale.
    fn apply(&self, pixels: &mut [f32]) {
        let size = self.weight.len();
        for row in pixels.chunks_exact_mut(size) {
            let mean = row.iter().map(|&v| v as f64).sum::<f64>() / size as f64;
            let spread = row.iter().map(|&v| (v as f64 - mean).powi(2)).sum::<f64>() / size as f64;
            let (mean, shrink) = (mean as f32, (1.0 / (spread + self.least).sqrt()) as f32);
            for ((v, weight), bias) in row.iter_mut().zip(&self.weight).zip(&self.bias) {
                *v = (*v - mean) * shrink * weight + bias;
            }
        }
    }
}

fn gate(picture: &Picture) -> Picture {
    let channels = picture.channels / 2;
    let mut pixels = Vec::with_capacity(picture.pixels.len() / 2);
    for pixel in picture.pixels.chunks_exact(picture.channels) {
        let (through, gate) = pixel.split_at(channels);
        pixels.extend(through.iter().zip(gate).map(|(v, &open)| v * sigmoid(open)));
    }
    Picture { pixels, channels, ..*picture }
}

/// Every step looks at all the others: the average of their values, weighted by how well key and query agree.
fn look_around(mixed: &Picture, heads: usize) -> Picture {
    let (rows, size) = (mixed.width, mixed.channels / 3);
    let own = size / heads;
    let mut pixels = vec![0f32; rows * size];
    let shared = Shared(pixels.as_mut_ptr());
    for_each(heads, &|head| {
        let part = |which: usize| {
            mixed.pixels.chunks_exact(3 * size).flat_map(move |row| &row[which * size + head * own..][..own]).copied()
        };
        let queries: Vec<f32> = part(0).collect();
        let keys = in_bands(&part(1).collect::<Vec<_>>(), rows, own);
        let keys = Bands { numbers: &keys, scales: &[], from: own, to: rows };
        let values: Vec<f32> = part(2).collect();
        let values = in_bands(&turned(&values, own), own, rows);
        let values = Bands { numbers: &values, scales: &[], from: rows, to: own };
        // Some rows at a time: for a long line, the whole table would be large.
        for (number, queries) in queries.chunks(TOGETHER * own).enumerate() {
            let count = queries.len() / own;
            let mut likeness = vec![0f32; count * rows];
            multiply_alone(queries, &keys, &mut likeness);
            likeness.chunks_exact_mut(rows).for_each(|likeness| to_shares(likeness, own));
            let mut seen = vec![0f32; count * own];
            multiply_alone(&likeness, &values, &mut seen);
            for (k, seen) in seen.chunks_exact(own).enumerate() {
                // SAFETY: each head has its own columns.
                unsafe { shared.part((number * TOGETHER + k) * size + head * own, own) }.copy_from_slice(seen);
            }
        }
    });
    Picture { pixels, height: 1, width: rows, channels: size }
}

/// Rows and columns exchanged.
fn turned(table: &[f32], columns: usize) -> Vec<f32> {
    let rows = table.len() / columns;
    (0..table.len()).map(|i| table[i % rows * columns + i / rows]).collect()
}

/// A table of `to` rows and `from` columns in the form that the multiplication needs.
fn in_bands(table: &[f32], to: usize, from: usize) -> Vec<f32> {
    let mut numbers = vec![0f32; to.next_multiple_of(WIDE) * from];
    for (row, line) in table.chunks_exact(from).enumerate() {
        let start = row / WIDE * WIDE * from + row % WIDE;
        line.iter().enumerate().for_each(|(column, v)| numbers[start + column * WIDE] = *v);
    }
    numbers
}

/// Softmax of the likeness, scaled by the size of a head.
fn to_shares(likeness: &mut [f32], size: usize) {
    let scale = 1.0 / (size as f32).sqrt();
    let most = likeness.iter().fold(f32::MIN, |most, &v| if v > most { v } else { most });
    likeness.iter_mut().for_each(|v| *v = exp((*v - most) * scale));
    let total: f32 = likeness.iter().sum();
    likeness.iter_mut().for_each(|v| *v /= total);
}

fn add_places(sequence: &mut Picture) {
    let size = sequence.channels;
    for (step, row) in sequence.pixels.chunks_exact_mut(size).enumerate() {
        for (k, pair) in row.chunks_exact_mut(2).enumerate() {
            let speed = ((2 * k) as f32 * (-(10000f64.ln()) / size as f64) as f32).exp();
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

// ---------- the curves ----------
impl Curve {
    fn apply(self, numbers: &mut [f32]) {
        match self {
            Curve::None => {}
            Curve::Relu => numbers.iter_mut().for_each(|v| *v = if *v > 0.0 { *v } else { 0.0 }),
            Curve::Gelu => numbers.iter_mut().for_each(|v| *v = gelu(*v)),
            Curve::Swish => numbers.iter_mut().for_each(|v| *v *= sigmoid(*v)),
            Curve::HardSigmoid => numbers.iter_mut().for_each(|v| *v = (*v / 6.0 + 0.5).clamp(0.0, 1.0)),
        }
    }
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

#[inline(always)]
fn sigmoid(x: f32) -> f32 {
    let small = exp(-x.abs());
    (if x > 0.0 { 1.0 } else { small }) / (1.0 + small)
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
