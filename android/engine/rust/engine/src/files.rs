//! The model files, by the names that build.py gives them: in a folder, or uncompressed inside another file, as Android
//! keeps them in the app.

use crate::messages::Problem;
use serde_json::{Value, json};
use std::collections::HashMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::PathBuf;

/// Languages, and the pack that recognises each.
const PACKS: [(&str, &str); 3] = [("ar", "ar.tzf"), ("en", "en-es-it-pt.tzf"), ("ur", "hi-mr-ur.tzf")];
pub const VOICE: &str = "silero_vad.onnx";
pub const DETECTOR: &str = "tinylid.bin";
pub const HARAKAT: &str = "harakat.bin";
pub const CHARACTERS: &str = "characters.json";
/// Languages whose handwriting can be learned, and the reader of each with its letters.
const READERS: [(&str, &str, &str); 3] = [
    ("ar", "learning-reader.bin", "learning-letters.txt"),
    ("ur", "learning-reader-ur.bin", "learning-letters-ur.txt"),
    ("en", "learning-reader-en.bin", "learning-letters-en.txt"), // with a word list
];
pub const FONT: &str = "learning-font.bin";

pub fn pack_of(language: &str) -> Option<&'static str> {
    PACKS.iter().find(|(one, _)| *one == language).map(|(_, pack)| *pack)
}

/// The files with the reader for a language and with its letters.
pub fn reader_of(language: &str) -> Option<(&'static str, &'static str)> {
    READERS.iter().find(|(one, ..)| *one == language).map(|(_, reader, letters)| (*reader, *letters))
}

/// Where the models are.
#[derive(Clone)]
pub enum Files {
    Folder(PathBuf),
    /// By name.
    Parts(HashMap<String, Part>),
}

/// Some bytes of a file.
#[derive(Clone)]
pub struct Part {
    pub path: PathBuf,
    pub start: u64,
    pub size: u64,
}

impl Files {
    /// Reads what NativeEngine.kt writes: the path of a folder, or lines of name, path, start and size with tabs between.
    pub fn parse(text: &str) -> Option<Files> {
        if !text.contains('\t') {
            return Some(Files::Folder(text.into()));
        }
        let parts = text.lines().map(|line| {
            let mut fields = line.split('\t');
            let (name, path) = (fields.next()?, fields.next()?);
            let (start, size) = (fields.next()?.parse().ok()?, fields.next()?.parse().ok()?);
            Some((name.to_owned(), Part { path: path.into(), start, size }))
        });
        parts.collect::<Option<_>>().map(Files::Parts)
    }

    /// What can be used with the files that are there.
    pub fn abilities(&self) -> Value {
        let all = |names: &[&str]| names.iter().all(|name| self.part(name).is_ok());
        let languages: Vec<&str> = PACKS.iter().filter(|(_, pack)| all(&[pack, VOICE])).map(|(language, _)| *language).collect();
        let hands: Vec<&str> = READERS.iter().filter(|(_, reader, letters)| all(&[reader, letters, FONT])).map(|(language, ..)| *language).collect();
        json!({
            "harakat": all(&[HARAKAT, CHARACTERS]),
            "notice": languages.len() > 1 && all(&[DETECTOR]),
            "learning": !hands.is_empty(),
            "hands": hands,
            "languages": languages,
        })
    }

    pub fn part(&self, name: &str) -> Result<Part, Problem> {
        match self {
            Files::Folder(folder) => {
                let path = folder.join(name);
                let size = std::fs::metadata(&path).map_err(|error| damaged(name, error))?.len();
                Ok(Part { path, start: 0, size })
            }
            Files::Parts(parts) => parts.get(name).cloned().ok_or_else(|| damaged(name, "missing")),
        }
    }

    pub fn read(&self, name: &str) -> Result<Vec<u8>, Problem> {
        let mut bytes = Vec::new();
        self.open(name)?.0.read_to_end(&mut bytes).map_err(|error| damaged(name, error))?;
        Ok(bytes)
    }

    pub fn read_text(&self, name: &str) -> Result<String, Problem> {
        String::from_utf8(self.read(name)?).map_err(|_| damaged(name, "not a text"))
    }

    /// A file of 16-bit numbers. It is read in pieces, so that it is never in memory twice.
    pub fn read_numbers(&self, name: &str) -> Result<Vec<u16>, Problem> {
        let (mut file, size) = self.open(name)?;
        if size % 2 != 0 {
            return Err(damaged(name, "cut off"));
        }
        let mut numbers = Vec::with_capacity(size as usize / 2);
        let mut piece = vec![0; 1 << 16];
        let mut left = size;
        while left > 0 {
            let now = left.min(piece.len() as u64) as usize;
            file.read_exact(&mut piece[..now]).map_err(|error| damaged(name, error))?;
            numbers.extend(piece[..now].chunks_exact(2).map(|two| u16::from_le_bytes([two[0], two[1]])));
            left -= now as u64;
        }
        Ok(numbers)
    }

    fn open(&self, name: &str) -> Result<(std::io::Take<File>, u64), Problem> {
        let Part { path, start, size } = self.part(name)?;
        let mut file = File::open(path).map_err(|error| damaged(name, error))?;
        let end = file.metadata().map_err(|error| damaged(name, error))?.len();
        if start.checked_add(size).is_none_or(|last| last > end) {
            return Err(damaged(name, "cut off"));
        }
        file.seek(SeekFrom::Start(start)).map_err(|error| damaged(name, error))?;
        Ok((file.take(size), size))
    }
}

pub fn damaged(name: &str, reason: impl std::fmt::Display) -> Problem {
    Problem::new("file_damaged", format!("{name}: {reason}"))
}
