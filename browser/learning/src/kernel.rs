//! Matrix multiplication, where the reader spends nearly all of its time.
//!
//! The weights stay 16-bit floats in memory, half the size, and only the few that are being used are widened.

use crate::threads::for_each;

pub const WIDE: usize = 8; // results that are computed together, side by side
const TALL: usize = 4; // rows of input that are computed together
const DEEP: usize = 512; // inputs per round, so that the widened weights stay in the processor's fast memory

/// A table of `to` rows and `from` columns, stored as bands of `WIDE` rows: for each column, the `WIDE` numbers together.
/// The last band is filled up with zeros. browser/learning/networks.py writes the weights in this form.
pub struct Bands<'a, T> {
    pub numbers: &'a [T],
    pub scales: &'a [f32], // of each row, if the numbers need them
    pub from: usize,
    pub to: usize,
}

/// Numbers that can become 32-bit floats a block at a time.
pub trait Weight: Copy + Sync {
    /// `scales` are those of the rows of this band.
    fn widen_into(block: &[Self], scales: &[f32], out: &mut [f32]);
}

impl Weight for f32 {
    fn widen_into(block: &[f32], _: &[f32], out: &mut [f32]) {
        out.copy_from_slice(block);
    }
}

impl Weight for u16 {
    /// The weights hold no infinite numbers, so shifting and scaling is all it takes, also for the tiniest ones.
    fn widen_into(block: &[u16], _: &[f32], out: &mut [f32]) {
        let scale = f32::from_bits((254 - 15) << 23); // 2^112
        for (out, &half) in out.iter_mut().zip(block) {
            let size = f32::from_bits((half as u32 & 0x7fff) << 13) * scale;
            *out = f32::from_bits(size.to_bits() | (half as u32 & 0x8000) << 16);
        }
    }
}

impl Weight for i8 {
    fn widen_into(block: &[i8], scales: &[f32], out: &mut [f32]) {
        let scales: &[f32; WIDE] = scales.try_into().expect("a scale for each row");
        for (out, block) in out.as_chunks_mut::<WIDE>().0.iter_mut().zip(block.as_chunks::<WIDE>().0) {
            for k in 0..WIDE {
                out[k] = block[k] as f32 * scales[k];
            }
        }
    }
}

/// `out` += `input` times the table. `input` has rows of `from` numbers, `out` rows of `to` numbers.
pub fn multiply<T: Weight>(input: &[f32], table: &Bands<'_, T>, out: &mut [f32]) {
    let out = Shared(out.as_mut_ptr());
    for_each(table.to.div_ceil(WIDE), &|band| multiply_band(input, table, band, &out));
}

/// The same without help from other threads, for work that is shared out already.
pub fn multiply_alone<T: Weight>(input: &[f32], table: &Bands<'_, T>, out: &mut [f32]) {
    let out = Shared(out.as_mut_ptr());
    (0..table.to.div_ceil(WIDE)).for_each(|band| multiply_band(input, table, band, &out));
}

fn multiply_band<T: Weight>(input: &[f32], table: &Bands<'_, T>, band: usize, out: &Shared) {
    let rows = input.len() / table.from;
    let width = WIDE.min(table.to - band * WIDE);
    let scales = if table.scales.is_empty() { &[] } else { &table.scales[band * WIDE..][..WIDE] };
    let mut widened = [0f32; DEEP * WIDE];
    for start in (0..table.from).step_by(DEEP) {
        let deep = DEEP.min(table.from - start);
        let widened = &mut widened[..deep * WIDE];
        T::widen_into(&table.numbers[(band * table.from + start) * WIDE..][..deep * WIDE], scales, widened);
        for row in (0..rows).step_by(TALL) {
            let tall = TALL.min(rows - row);
            let sums = block(&input[row * table.from + start..], table.from, tall, widened);
            for (k, sums) in sums.iter().enumerate().take(tall) {
                // SAFETY: each band writes only its own columns.
                let own = unsafe { out.part((row + k) * table.to + band * WIDE, width) };
                own.iter_mut().zip(sums).for_each(|(out, sum)| *out += sum);
            }
        }
    }
}

/// A place that several threads write to, each to its own part.
pub struct Shared(pub *mut f32);
unsafe impl Sync for Shared {}

impl Shared {
    /// # Safety: no two threads may ask for the same numbers.
    #[allow(clippy::mut_from_ref)]
    pub unsafe fn part(&self, start: usize, count: usize) -> &mut [f32] {
        unsafe { std::slice::from_raw_parts_mut(self.0.add(start), count) }
    }
}

/// Up to `TALL` rows of input, `stride` numbers apart, times one band.
#[inline(always)]
fn block(input: &[f32], stride: usize, tall: usize, band: &[f32]) -> [[f32; WIDE]; TALL] {
    let deep = band.len() / WIDE;
    // Rows that do not exist repeat the first one; the caller drops their results.
    let rows: [&[f32]; TALL] = std::array::from_fn(|k| &input[if k < tall { k * stride } else { 0 }..][..deep]);
    let mut out = [[0f32; WIDE]; TALL];
    // SAFETY: `deep` numbers are there in each row, and `deep * WIDE` in the band.
    unsafe {
        let mut sums = [[four::same(&0.0); 2]; TALL];
        for i in 0..deep {
            let left = four::load(band.as_ptr().add(i * WIDE));
            let right = four::load(band.as_ptr().add(i * WIDE + 4));
            for k in 0..TALL {
                let x = four::same(rows[k].as_ptr().add(i));
                sums[k][0] = four::add_product(sums[k][0], x, left);
                sums[k][1] = four::add_product(sums[k][1], x, right);
            }
        }
        for k in 0..TALL {
            four::store(out[k].as_mut_ptr(), sums[k][0]);
            four::store(out[k].as_mut_ptr().add(4), sums[k][1]);
        }
    }
    out
}

/// Four numbers at a time.
mod four {
    use std::arch::wasm32::*;

    #[inline(always)]
    pub unsafe fn load(from: *const f32) -> v128 {
        unsafe { v128_load(from.cast()) }
    }

    /// The same number four times.
    #[inline(always)]
    pub unsafe fn same(from: *const f32) -> v128 {
        unsafe { v128_load32_splat(from.cast()) }
    }

    #[inline(always)]
    pub unsafe fn store(to: *mut f32, numbers: v128) {
        unsafe { v128_store(to.cast(), numbers) }
    }

    #[inline(always)]
    pub fn add_product(sum: v128, a: v128, b: v128) -> v128 {
        #[cfg(target_feature = "relaxed-simd")]
        return f32x4_relaxed_madd(a, b, sum);
        #[cfg(not(target_feature = "relaxed-simd"))]
        f32x4_add(sum, f32x4_mul(a, b))
    }
}
