//! Bytes as text, because answers to the page are always text, and so is the input of the test program.

use crate::messages::Problem;

const DIGITS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

pub fn encode(bytes: &[u8]) -> String {
    let mut text = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for three in bytes.chunks(3) {
        let number = (0..3).fold(0u32, |number, i| number << 8 | *three.get(i).unwrap_or(&0) as u32);
        for place in 0..4 {
            let digit = DIGITS[(number >> (18 - 6 * place) & 63) as usize];
            text.push(if place <= three.len() { digit as char } else { '=' });
        }
    }
    text
}

pub fn decode(text: &str) -> Result<Vec<u8>, Problem> {
    let wrong = || Problem::bad("the data is not base64");
    if text.len() % 4 != 0 {
        return Err(wrong());
    }
    let digits = text.trim_end_matches('=');
    if text.len() - digits.len() > 2 {
        return Err(wrong());
    }
    let mut bytes = Vec::with_capacity(text.len() / 4 * 3);
    for four in digits.as_bytes().chunks(4) {
        let mut number = 0u32;
        for i in 0..4 {
            let value = four.get(i).map_or(Some(0), |digit| DIGITS.iter().position(|one| one == digit));
            number = number << 6 | value.ok_or_else(wrong)? as u32;
        }
        bytes.extend_from_slice(&number.to_be_bytes()[1..four.len()]);
    }
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn there_and_back() {
        for (bytes, text) in [(&b""[..], ""), (b"f", "Zg=="), (b"fo", "Zm8="), (b"foo", "Zm9v"), (&[0, 255, 254, 3], "AP/+Aw==")] {
            assert_eq!(encode(bytes), text);
            assert_eq!(decode(text).unwrap(), bytes);
        }
    }

    #[test]
    fn damaged() {
        for text in ["A", "A===", "====", "Zm9 ", "Zm=v", "سلام"] {
            assert!(decode(text).is_err(), "{text}");
        }
    }
}
