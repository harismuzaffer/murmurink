//! Three layers of recurrent units that read the text in both directions, two layers of attention over the whole
//! text, eight small networks whose answers are averaged, and a choice between 16 combinations of marks.

const SIZE: usize = 320; // numbers per character between the layers
const HALF: usize = SIZE / 2;
const WIDE: usize = 2 * SIZE;
const HEADS: usize = 8;
const HEAD: usize = SIZE / HEADS;
const CHOICES: usize = 16;
const CHARACTERS: usize = 175;

pub struct Network {
    embedding: Vec<f32>,
    recurrent: Vec<[Recurrent; 2]>, // forwards and backwards
    context: Scale,
    attention: Vec<Attention>,
    experts: Vec<Expert>,
    feature: Scale,
    classifier: Linear,
}

struct Attention {
    before: Scale,
    mix: Linear, // query, key and value side by side
    out: Linear,
    share: Vec<f32>,
    before_wide: Scale,
    widen: Linear,
    narrow: Linear,
    wide_share: Vec<f32>,
}

struct Expert {
    gate: f32,
    widen: Linear,
    narrow: Linear,
}

/// Hands out the weights in the order in which browser/build.py wrote them.
struct Weights<'a>(&'a [u16]);

impl Weights<'_> {
    fn take(&mut self, count: usize) -> Option<Vec<f32>> {
        let (now, rest) = self.0.split_at_checked(count)?;
        self.0 = rest;
        Some(now.iter().map(|&half| widen(half)).collect())
    }

    fn linear(&mut self, from: usize, to: usize) -> Option<Linear> {
        let weight = self.take(to * from)?;
        // Column after column, because the compiler can add columns several numbers at a time, but not sum up rows.
        let columns = (0..from * to).map(|i| weight[i % to * from + i / to]).collect();
        Some(Linear { columns, bias: self.take(to)?, to })
    }

    fn scale(&mut self, size: usize) -> Option<Scale> {
        Some(Scale { weight: self.take(size)?, bias: self.take(size)? })
    }

    fn recurrent(&mut self) -> Option<Recurrent> {
        Some(Recurrent { input: self.linear(SIZE, 3 * HALF)?, memory: self.linear(HALF, 3 * HALF)? })
    }

    fn attention(&mut self) -> Option<Attention> {
        Some(Attention {
            before: self.scale(SIZE)?,
            mix: self.linear(SIZE, 3 * SIZE)?,
            out: self.linear(SIZE, SIZE)?,
            share: self.take(SIZE)?,
            before_wide: self.scale(SIZE)?,
            widen: self.linear(SIZE, WIDE)?,
            narrow: self.linear(WIDE, SIZE)?,
            wide_share: self.take(SIZE)?,
        })
    }

    fn expert(&mut self) -> Option<Expert> {
        Some(Expert { gate: self.take(1)?[0], widen: self.linear(SIZE, WIDE)?, narrow: self.linear(WIDE, HALF)? })
    }
}

/// A 16-bit float as a 32-bit one. The file has no infinite numbers.
fn widen(half: u16) -> f32 {
    let sign = if half & 0x8000 == 0 { 1.0 } else { -1.0 };
    let (exponent, fraction) = ((half >> 10 & 31) as i32, (half & 1023) as f32);
    let size = if exponent == 0 { fraction * 2f32.powi(-24) } else { (1024.0 + fraction) * 2f32.powi(exponent - 25) };
    sign * size
}

struct Linear {
    columns: Vec<f32>,
    bias: Vec<f32>,
    to: usize,
}

impl Linear {
    fn from(&self) -> usize {
        self.columns.len() / self.to
    }

    /// Every row of `x` times the weights, plus the bias.
    fn apply(&self, x: &[f32]) -> Vec<f32> {
        let mut out = self.bias.repeat(x.len() / self.from());
        for (row, out) in x.chunks_exact(self.from()).zip(out.chunks_exact_mut(self.to)) {
            self.add_to(row, out);
        }
        out
    }

    /// Adds one row times the weights to `out`. Four columns at once save most of the reading and writing of `out`.
    fn add_to(&self, row: &[f32], out: &mut [f32]) {
        let to = self.to;
        for (four, columns) in row.chunks_exact(4).zip(self.columns.chunks_exact(4 * to)) {
            let (a, rest) = columns.split_at(to);
            let (b, rest) = rest.split_at(to);
            let (c, d) = rest.split_at(to);
            for ((((out, a), b), c), d) in out.iter_mut().zip(a).zip(b).zip(c).zip(d) {
                *out += four[0] * a + four[1] * b + four[2] * c + four[3] * d;
            }
        }
    }
}

/// Brings each row to mean 0 and spread 1, then to the learned scale.
struct Scale {
    weight: Vec<f32>,
    bias: Vec<f32>,
}

impl Scale {
    fn apply(&self, x: &[f32]) -> Vec<f32> {
        let mut out = x.to_vec();
        for row in out.chunks_exact_mut(self.weight.len()) {
            let count = row.len() as f32;
            let mean = row.iter().sum::<f32>() / count;
            let spread = (row.iter().map(|v| (v - mean) * (v - mean)).sum::<f32>() / count + 1e-5).sqrt();
            for ((v, weight), bias) in row.iter_mut().zip(&self.weight).zip(&self.bias) {
                *v = (*v - mean) / spread * weight + bias;
            }
        }
        out
    }
}

/// One layer of gated recurrent units (GRU) in one direction.
struct Recurrent {
    input: Linear,
    memory: Linear,
}

impl Recurrent {
    /// Writes the memory after each row to column `at` of `out`, which has SIZE columns.
    fn read(&self, x: &[f32], backwards: bool, out: &mut [f32], at: usize) {
        let given = self.input.apply(x);
        let rows = x.len() / SIZE;
        let mut memory = vec![0f32; HALF];
        for step in 0..rows {
            let row = if backwards { rows - 1 - step } else { step };
            let given = &given[row * 3 * HALF..(row + 1) * 3 * HALF];
            let mut remembered = self.memory.bias.clone();
            self.memory.add_to(&memory, &mut remembered);
            for i in 0..HALF {
                let reset = sigmoid(given[i] + remembered[i]);
                let keep = sigmoid(given[HALF + i] + remembered[HALF + i]);
                let new = (given[2 * HALF + i] + reset * remembered[2 * HALF + i]).tanh();
                memory[i] = new + keep * (memory[i] - new);
            }
            out[row * SIZE + at..row * SIZE + at + HALF].copy_from_slice(&memory);
        }
    }
}

impl Attention {
    fn apply(&self, x: &mut [f32]) {
        let mixed = self.mix.apply(&self.before.apply(x));
        add(x, &self.out.apply(&look_around(&mixed)), &self.share);
        let mut wide = self.widen.apply(&self.before_wide.apply(x));
        wide.iter_mut().for_each(|v| *v = gelu(*v));
        add(x, &self.narrow.apply(&wide), &self.wide_share);
    }
}

/// Every character looks at all the others: the average of their values, weighted by how well key and query agree.
fn look_around(mixed: &[f32]) -> Vec<f32> {
    let rows = mixed.len() / (3 * SIZE);
    let part = |row: usize, which: usize, head: usize| {
        let start = row * 3 * SIZE + which * SIZE + head * HEAD;
        &mixed[start..start + HEAD]
    };
    let mut out = vec![0f32; rows * SIZE];
    let mut likeness = vec![0f32; rows];
    for head in 0..HEADS {
        // The keys column after column, for the same reason as in `Linear`.
        let mut keys = vec![0f32; rows * HEAD];
        for row in 0..rows {
            for (i, v) in part(row, 1, head).iter().enumerate() {
                keys[i * rows + row] = *v;
            }
        }
        for row in 0..rows {
            likeness.fill(0.0);
            for (query, keys) in part(row, 0, head).iter().zip(keys.chunks_exact(rows)) {
                likeness.iter_mut().zip(keys).for_each(|(sum, key)| *sum += query * key);
            }
            to_shares(&mut likeness);
            let out = &mut out[row * SIZE + head * HEAD..][..HEAD];
            for (other, share) in likeness.iter().enumerate() {
                out.iter_mut().zip(part(other, 2, head)).for_each(|(sum, value)| *sum += share * value);
            }
        }
    }
    out
}

/// Softmax of the likeness, scaled by the size of a head.
fn to_shares(likeness: &mut [f32]) {
    let scale = 1.0 / (HEAD as f32).sqrt();
    let most = likeness.iter().fold(f32::MIN, |most, v| most.max(*v));
    likeness.iter_mut().for_each(|v| *v = ((*v - most) * scale).exp());
    let total: f32 = likeness.iter().sum();
    likeness.iter_mut().for_each(|v| *v /= total);
}

/// Adds the rows of `more` to `x`, each column by its share.
fn add(x: &mut [f32], more: &[f32], share: &[f32]) {
    for (x, more) in x.chunks_exact_mut(SIZE).zip(more.chunks_exact(SIZE)) {
        for ((x, more), share) in x.iter_mut().zip(more).zip(share) {
            *x += share * more;
        }
    }
}

fn sigmoid(x: f32) -> f32 {
    1.0 / (1.0 + (-x).exp())
}

/// x times the normal distribution up to x, with the same formula as network.py.
fn gelu(x: f32) -> f32 {
    let size = x.abs() * std::f32::consts::FRAC_1_SQRT_2;
    let t = 1.0 / (1.0 + 0.3275911 * size);
    let series = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))));
    let tail = series * (-size * size).exp() / 2.0;
    x * if x > 0.0 { 1.0 - tail } else { tail }
}

impl Network {
    /// None if the number of weights is not exactly right.
    pub fn new(weights: &[u16]) -> Option<Network> {
        let mut weights = Weights(weights);
        let network = Network {
            embedding: weights.take(CHARACTERS * SIZE)?,
            recurrent: (0..3).map(|_| Some([weights.recurrent()?, weights.recurrent()?])).collect::<Option<_>>()?,
            context: weights.scale(SIZE)?,
            attention: (0..2).map(|_| weights.attention()).collect::<Option<_>>()?,
            experts: (0..8).map(|_| weights.expert()).collect::<Option<_>>()?,
            feature: weights.scale(HALF)?,
            classifier: weights.linear(HALF, CHOICES)?,
        };
        weights.0.is_empty().then_some(network)
    }

    /// The best of the 16 choices for each character.
    pub fn marks(&self, characters: &[u8]) -> Vec<u8> {
        self.scores(characters).chunks_exact(CHOICES).map(best).collect()
    }

    fn scores(&self, characters: &[u8]) -> Vec<f32> {
        let embedded: Vec<f32> = characters.iter().flat_map(|&c| &self.embedding[c as usize * SIZE..][..SIZE]).copied().collect();
        let mut x = embedded.clone();
        for [forwards, backwards] in &self.recurrent {
            let mut out = vec![0f32; x.len()];
            forwards.read(&x, false, &mut out, 0);
            backwards.read(&x, true, &mut out, HALF);
            x = out;
        }
        x.iter_mut().zip(&embedded).for_each(|(x, embedded)| *x += embedded);
        x = self.context.apply(&x);
        self.attention.iter().for_each(|layer| layer.apply(&mut x));
        let mut answers = vec![0f32; characters.len() * HALF];
        for expert in &self.experts {
            let gated: Vec<f32> = x.iter().map(|v| v * expert.gate).collect();
            let mut wide = expert.widen.apply(&gated);
            wide.iter_mut().for_each(|v| *v = gelu(*v));
            let answer = expert.narrow.apply(&wide);
            answers.iter_mut().zip(&answer).for_each(|(sum, v)| *sum += v / self.experts.len() as f32);
        }
        self.classifier.apply(&self.feature.apply(&answers))
    }
}

/// The place of the highest score, the first one if two are equal.
fn best(scores: &[f32]) -> u8 {
    (1..scores.len()).fold(0, |best, i| if scores[i] > scores[best] { i } else { best }) as u8
}
