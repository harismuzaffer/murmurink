//! Runs one network of browser/learning/networks.py on one line, for tests/android/engine/test_networks.py:
//!
//!     khatt-network FILE HEIGHT WRITING < line > scores
//!
//! Both are 32-bit floats: the picture row by row, of which WRITING columns are not padding, and one row of
//! log-probabilities per step.

use khatt_learning::{run_network, with_threads};
use std::io::{Read, Write};
use std::sync::Arc;

const THREADS: usize = 2;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let given: Vec<String> = std::env::args().skip(1).collect();
    let [file, height, writing] = given.as_slice() else { return Err("khatt-network FILE HEIGHT WRITING".into()) };
    let (height, writing) = (height.parse()?, writing.parse()?);
    let weights = std::fs::read(file)?.chunks_exact(2).map(|two| u16::from_le_bytes([two[0], two[1]])).collect();
    let mut bytes = Vec::new();
    std::io::stdin().read_to_end(&mut bytes)?;
    let line = bytes.chunks_exact(4).map(|four| f32::from_le_bytes([four[0], four[1], four[2], four[3]])).collect();
    let scores = with_threads(THREADS, Arc::default(), || run_network(weights, line, height, writing)).ok_or("the file is damaged")?;
    let bytes: Vec<u8> = scores.iter().flat_map(|score| score.to_le_bytes()).collect();
    Ok(std::io::stdout().write_all(&bytes)?)
}
