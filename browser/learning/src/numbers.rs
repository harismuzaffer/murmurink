//! What the Python code takes from numpy and from its own random numbers, with the same results.

/// Rounds halves to the even neighbour, as Python and numpy do.
pub fn round(v: f64) -> i64 {
    v.round_ties_even() as i64
}

pub fn median(values: &[f64]) -> f64 {
    percentile(values, 50.0)
}

/// Between two values the result lies on the line between them, as in numpy.
pub fn percentile(values: &[f64], percent: f64) -> f64 {
    let mut sorted = values.to_vec();
    sorted.sort_unstable_by(f64::total_cmp);
    let place = percent / 100.0 * (sorted.len() - 1) as f64;
    let (low, share) = (place.floor() as usize, place.fract());
    let (a, b) = (sorted[low], sorted[(low + 1).min(sorted.len() - 1)]);
    if share >= 0.5 { b - (b - a) * (1.0 - share) } else { a + (b - a) * share }
}

/// The median of 32-bit floats, which numpy also returns as one.
pub fn median_f32(mut values: Vec<f32>) -> f32 {
    let half = values.len() / 2;
    let (_, &mut upper, _) = values.select_nth_unstable_by(half, f32::total_cmp);
    if values.len() % 2 == 1 {
        return upper;
    }
    let lower = values[..half].iter().copied().fold(f32::MIN, f32::max);
    (lower + upper) / 2.0
}

/// The line through the points at each place; flat before the first and after the last. `at` must rise.
pub fn interpolate(places: impl Iterator<Item = f64>, at: &[f64], values: &[f64]) -> Vec<f64> {
    places.map(|x| {
        let next = at.partition_point(|&a| a <= x);
        if next == 0 {
            return values[0];
        }
        if next == at.len() {
            return values[next - 1];
        }
        let slope = (values[next] - values[next - 1]) / (at[next] - at[next - 1]);
        slope * (x - at[next - 1]) + values[next - 1]
    }).collect()
}

/// Sum of 32-bit floats in the order in which numpy adds them, because the order decides the last digits.
pub fn sum(values: &[f32]) -> f32 {
    let n = values.len();
    if n < 8 {
        return values.iter().fold(0.0, |sum, v| sum + v);
    }
    if n <= 128 {
        let mut sums: [f32; 8] = values[..8].try_into().unwrap();
        let eights = values[8..].chunks_exact(8);
        let rest = eights.remainder();
        eights.for_each(|eight| sums.iter_mut().zip(eight).for_each(|(sum, v)| *sum += v));
        let [a, b, c, d, e, f, g, h] = sums;
        return rest.iter().fold(((a + b) + (c + d)) + ((e + f) + (g + h)), |sum, v| sum + v);
    }
    let half = n / 2 - n / 2 % 8;
    sum(&values[..half]) + sum(&values[half..])
}

/// The polynomial of this degree that lies closest to the points, at each place from 0 to `count` - 1.
pub fn fitted_curve(at: &[f64], values: &[f64], degree: usize, count: usize) -> Vec<f64> {
    let factors = fitted_polynomial(at, values, degree);
    (0..count).map(|x| factors.iter().fold(0.0, |y, f| y * x as f64 + f)).collect()
}

/// Its factors, that of the highest power first.
pub fn fitted_polynomial(at: &[f64], values: &[f64], degree: usize) -> Vec<f64> {
    let (rows, columns) = (at.len(), degree + 1);
    // Householder's method on the powers of the places, each scaled to length 1; the highest power comes first.
    let mut table: Vec<Vec<f64>> = (0..columns).map(|c| at.iter().map(|x| x.powi((degree - c) as i32)).collect()).collect();
    let lengths: Vec<f64> = table.iter().map(|c| length(c)).collect();
    table.iter_mut().zip(&lengths).for_each(|(c, length)| c.iter_mut().for_each(|v| *v /= length));
    let mut wanted = values.to_vec();
    for k in 0..columns {
        let size = length(&table[k][k..]);
        let alpha = if table[k][k] > 0.0 { -size } else { size };
        let mut mirror = table[k][k..].to_vec();
        mirror[0] -= alpha;
        let square: f64 = mirror.iter().map(|v| v * v).sum();
        for column in table[k..].iter_mut().chain([&mut wanted]) {
            let share = 2.0 * mirror.iter().zip(&column[k..]).map(|(a, b)| a * b).sum::<f64>() / square;
            column[k..].iter_mut().zip(&mirror).for_each(|(v, m)| *v -= share * m);
        }
    }
    let mut factors = vec![0f64; columns];
    debug_assert!(rows >= columns);
    for k in (0..columns).rev() {
        let known: f64 = (k + 1..columns).map(|c| table[c][k] * factors[c]).sum();
        factors[k] = (wanted[k] - known) / table[k][k];
    }
    factors.iter_mut().zip(&lengths).for_each(|(f, length)| *f /= length);
    factors
}

fn length(values: &[f64]) -> f64 {
    values.iter().map(|v| v * v).sum::<f64>().sqrt()
}

/// Python's random numbers (Mersenne Twister), so that the same words are practised with the same samples.
pub struct Random {
    state: [u32; 624],
    at: usize,
}

impl Random {
    pub fn new(seed: u32) -> Random {
        let mut state = [0u32; 624];
        state[0] = 19_650_218;
        for i in 1..624 {
            state[i] = 1_812_433_253u32.wrapping_mul(state[i - 1] ^ state[i - 1] >> 30).wrapping_add(i as u32);
        }
        let mut i = 1;
        for _ in 0..624 {
            state[i] = (state[i] ^ (state[i - 1] ^ state[i - 1] >> 30).wrapping_mul(1_664_525)).wrapping_add(seed);
            i += 1;
            if i == 624 {
                state[0] = state[623];
                i = 1;
            }
        }
        for _ in 0..623 {
            state[i] = (state[i] ^ (state[i - 1] ^ state[i - 1] >> 30).wrapping_mul(1_566_083_941)).wrapping_sub(i as u32);
            i += 1;
            if i == 624 {
                state[0] = state[623];
                i = 1;
            }
        }
        state[0] = 0x8000_0000;
        Random { state, at: 624 }
    }

    fn next(&mut self) -> u32 {
        if self.at == 624 {
            for i in 0..624 {
                let y = self.state[i] & 0x8000_0000 | self.state[(i + 1) % 624] & 0x7fff_ffff;
                self.state[i] = self.state[(i + 397) % 624] ^ y >> 1 ^ (y & 1) * 0x9908_b0df;
            }
            self.at = 0;
        }
        let mut y = self.state[self.at];
        self.at += 1;
        y ^= y >> 11;
        y ^= y << 7 & 0x9d2c_5680;
        y ^= y << 15 & 0xefc6_0000;
        y ^ y >> 18
    }

    /// From 0 up to, but not including 1.
    pub fn random(&mut self) -> f64 {
        let (a, b) = (self.next() >> 5, self.next() >> 6);
        (a as f64 * 67_108_864.0 + b as f64) / 9_007_199_254_740_992.0
    }

    pub fn uniform(&mut self, low: f64, high: f64) -> f64 {
        low + (high - low) * self.random()
    }

    pub fn below(&mut self, count: usize) -> usize {
        let bits = usize::BITS - count.leading_zeros();
        loop {
            let number = (self.next() >> (32 - bits)) as usize;
            if number < count {
                return number;
            }
        }
    }

    pub fn choice<T: Copy>(&mut self, some: &[T]) -> T {
        some[self.below(some.len())]
    }

    /// `count` different numbers below `all`.
    pub fn sample(&mut self, all: usize, count: usize) -> Vec<usize> {
        let mut limit = 21;
        if count > 5 {
            limit += 4usize.pow((count as f64 * 3.0).log(4.0).ceil() as u32);
        }
        if all <= limit {
            let mut pool: Vec<usize> = (0..all).collect();
            return (0..count).map(|i| {
                let j = self.below(all - i);
                let chosen = pool[j];
                pool[j] = pool[all - i - 1];
                chosen
            }).collect();
        }
        let mut chosen = Vec::with_capacity(count);
        while chosen.len() < count {
            let j = self.below(all);
            if !chosen.contains(&j) {
                chosen.push(j);
            }
        }
        chosen
    }
}

/// The checksum that Python calls zlib.crc32.
pub fn crc32(bytes: &[u8]) -> u32 {
    !bytes.iter().fold(!0u32, |crc, &byte| {
        (0..8).fold(crc ^ byte as u32, |crc, _| if crc & 1 == 1 { crc >> 1 ^ 0xedb8_8320 } else { crc >> 1 })
    })
}
