//! The models of a recording that follows the speaker, as following.rs wants them. The page keeps the files; a model is
//! loaded when it is first needed, in the middle of a recording, and stays.

use crate::messages::Problem;
pub use crate::reading::{Manner, Reader};
use std::collections::HashMap;
use std::sync::Arc;
use tinyasr::{Models, lid};

#[link(wasm_import_module = "env")]
unsafe extern "C" {
    /// From now on `pack_size` and `read_pack` mean this file. Returns 0 if the page does not have it.
    fn choose_file(name: *const u8, length: usize) -> u32;
    fn pack_size() -> usize;
    fn read_pack(offset: usize, target: *mut u8, size: usize) -> u32;
}

const DETECTOR: &str = "detector";
const VOICE: &str = "voice";

pub struct Shelf {
    packs: HashMap<String, Arc<Models>>,
    detector: Option<Arc<lid::Model>>,
    threads: usize,
}

impl Shelf {
    /// `pack` is there already.
    pub fn new(language: &str, pack: Arc<Models>, threads: usize) -> Shelf {
        Shelf { packs: HashMap::from([(language.to_owned(), pack)]), detector: None, threads }
    }

    pub fn pack(&mut self, language: &str) -> Result<Arc<Models>, Problem> {
        if let Some(pack) = self.packs.get(language) {
            return Ok(pack.clone());
        }
        let voice = read(VOICE)?;
        choose(language)?;
        let mut pack = Models::load_from_host(&voice).map_err(|reason| damaged(language, reason))?;
        pack.set_parallel_for(self.threads, share);
        let pack = Arc::new(pack);
        self.packs.insert(language.to_owned(), pack.clone());
        Ok(pack)
    }

    /// The model that finds speech and names its language.
    pub fn detector(&mut self) -> Result<Arc<lid::Model>, Problem> {
        if let Some(detector) = &self.detector {
            return Ok(detector.clone());
        }
        let mut detector = lid::Model::from_bytes(&read(DETECTOR)?).map_err(|reason| damaged(DETECTOR, reason))?;
        detector.set_vad(&read(VOICE)?).map_err(|reason| damaged(VOICE, reason))?;
        detector.set_parallel_for(self.threads, share);
        let detector = Arc::new(detector);
        self.detector = Some(detector.clone());
        Ok(detector)
    }

    /// Begins to read in a language.
    pub fn reader(&mut self, language: &str, manner: &Manner) -> Result<Reader, Problem> {
        Reader::begin(self.pack(language)?, language, manner)
    }
}

#[cfg(target_feature = "atomics")]
use crate::threads::share;

/// One thread: `set_parallel_for` never calls it then.
#[cfg(not(target_feature = "atomics"))]
fn share(count: usize, task: &(dyn Fn(usize) + Sync)) {
    (0..count).for_each(task);
}

fn choose(name: &str) -> Result<(), Problem> {
    // SAFETY: JavaScript reads the name before it returns.
    let is_there = unsafe { choose_file(name.as_ptr(), name.len()) } != 0;
    if is_there { Ok(()) } else { Err(Problem::new("file_missing", format!("the page has no file {name:?}"))) }
}

/// A whole small file.
fn read(name: &str) -> Result<Vec<u8>, Problem> {
    choose(name)?;
    // SAFETY: JavaScript writes `pack_size` bytes, for which there is room.
    let mut bytes = vec![0; unsafe { pack_size() }];
    let is_read = unsafe { read_pack(0, bytes.as_mut_ptr(), bytes.len()) } != 0;
    if is_read { Ok(bytes) } else { Err(Problem::new("file_missing", format!("{name:?} cannot be read"))) }
}

fn damaged(name: &str, reason: &str) -> Problem {
    Problem::new("file_damaged", format!("{name:?}: {reason}"))
}
