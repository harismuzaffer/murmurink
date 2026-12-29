//! Pictures and other tables of numbers.
use std::ops::{Index, IndexMut};

#[derive(Clone, Default)]
pub struct Grid<T> {
    pub data: Vec<T>, // row after row
    pub height: usize,
    pub width: usize,
}

impl<T: Copy + Default> Grid<T> {
    pub fn new(height: usize, width: usize) -> Grid<T> {
        Grid { data: vec![T::default(); height * width], height, width }
    }

    pub fn filled(height: usize, width: usize, value: T) -> Grid<T> {
        Grid { data: vec![value; height * width], height, width }
    }

    pub fn from(data: Vec<T>, height: usize, width: usize) -> Grid<T> {
        assert_eq!(data.len(), height * width);
        Grid { data, height, width }
    }

    pub fn row(&self, y: usize) -> &[T] {
        &self.data[y * self.width..][..self.width]
    }

    pub fn row_mut(&mut self, y: usize) -> &mut [T] {
        &mut self.data[y * self.width..][..self.width]
    }

    pub fn rows(&self) -> impl DoubleEndedIterator<Item = &[T]> + ExactSizeIterator {
        self.data.chunks_exact(self.width.max(1))
    }

    pub fn map<U: Copy + Default>(&self, change: impl Fn(T) -> U) -> Grid<U> {
        Grid { data: self.data.iter().map(|&v| change(v)).collect(), height: self.height, width: self.width }
    }

    /// Rows and columns exchanged.
    pub fn turned_over(&self) -> Grid<T> {
        const BLOCK: usize = 32; // reading a large picture column by column is slow
        let mut out = Grid::new(self.width, self.height);
        for top in (0..self.height).step_by(BLOCK) {
            for left in (0..self.width).step_by(BLOCK) {
                for y in top..(top + BLOCK).min(self.height) {
                    for x in left..(left + BLOCK).min(self.width) {
                        out.data[x * self.height + y] = self.data[y * self.width + x];
                    }
                }
            }
        }
        out
    }

    /// The part from `top` to `bottom` and `left` to `right`, the ends not included.
    pub fn part(&self, top: usize, bottom: usize, left: usize, right: usize) -> Grid<T> {
        let mut data = Vec::with_capacity((bottom - top) * (right - left));
        (top..bottom).for_each(|y| data.extend_from_slice(&self.row(y)[left..right]));
        Grid { data, height: bottom - top, width: right - left }
    }

    /// With empty rows and columns around it.
    pub fn padded(&self, up: usize, down: usize, left: usize, right: usize) -> Grid<T> {
        let mut out = Grid::new(self.height + up + down, self.width + left + right);
        for y in 0..self.height {
            out.row_mut(y + up)[left..left + self.width].copy_from_slice(self.row(y));
        }
        out
    }

    /// For each column: whether any number in it passes.
    pub fn columns_with(&self, passes: impl Fn(T) -> bool) -> Vec<bool> {
        let mut found = vec![false; self.width];
        for row in self.rows() {
            row.iter().zip(&mut found).for_each(|(&v, found)| *found |= passes(v));
        }
        found
    }

    /// For each row: whether any number in it passes.
    pub fn rows_with(&self, passes: impl Fn(T) -> bool) -> Vec<bool> {
        self.rows().map(|row| row.iter().any(|&v| passes(v))).collect()
    }

    /// Top, bottom, left and right of the numbers that pass; the ends are exclusive.
    pub fn bounds(&self, passes: impl Fn(T) -> bool) -> Option<[usize; 4]> {
        let (rows, columns) = (self.rows_with(&passes), self.columns_with(&passes));
        let first = |some: &[bool]| some.iter().position(|&v| v);
        let last = |some: &[bool]| some.iter().rposition(|&v| v);
        Some([first(&rows)?, last(&rows)? + 1, first(&columns)?, last(&columns)? + 1])
    }
}

impl<T> Index<(usize, usize)> for Grid<T> {
    type Output = T;
    /// Row, then column.
    fn index(&self, (y, x): (usize, usize)) -> &T {
        &self.data[y * self.width + x]
    }
}

impl<T> IndexMut<(usize, usize)> for Grid<T> {
    fn index_mut(&mut self, (y, x): (usize, usize)) -> &mut T {
        &mut self.data[y * self.width + x]
    }
}

/// A picture that is mostly empty, stored without its zeros.
#[derive(Clone)]
pub struct Sparse<T> {
    runs: Vec<(u32, u32)>, // first place and length of each stretch without a zero
    values: Vec<T>,
    pub height: usize,
    pub width: usize,
}

impl<T: Copy + Default + PartialEq> Sparse<T> {
    pub fn pack(grid: &Grid<T>) -> Sparse<T> {
        let (mut runs, mut values, zero) = (Vec::<(u32, u32)>::new(), Vec::new(), T::default());
        for (place, &value) in grid.data.iter().enumerate().filter(|(_, v)| **v != zero) {
            match runs.last_mut() {
                Some((start, length)) if (*start + *length) as usize == place => *length += 1,
                _ => runs.push((place as u32, 1)),
            }
            values.push(value);
        }
        values.shrink_to_fit();
        runs.shrink_to_fit();
        Sparse { runs, values, height: grid.height, width: grid.width }
    }

    pub fn unpack(&self) -> Grid<T> {
        let mut grid = Grid::new(self.height, self.width);
        let mut at = 0;
        for &(start, length) in &self.runs {
            grid.data[start as usize..][..length as usize].copy_from_slice(&self.values[at..][..length as usize]);
            at += length as usize;
        }
        grid
    }
}
