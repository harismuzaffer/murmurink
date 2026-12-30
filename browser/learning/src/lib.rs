//! Learns a handwriting from page photos in the browser. The Python code in khatt/handwriting/ is the model for every
//! step, and each file here names the one it follows. web/engine/learning/worker.js calls the functions below.

mod cutting;
mod drawing;
mod font;
mod grid;
mod kernel;
mod learning;
mod letters;
mod network;
mod numbers;
mod page;
mod profile;
mod reader;
mod samples;
mod threads;
mod urdu;
mod vision;

#[cfg(not(target_arch = "wasm32"))]
compile_error!("This program is for the browser: build it with browser/learning/build.py");

use font::BaseFont;
use learning::Learner;
use letters::Language;
use network::Network;
use page::Intake;
use profile::Profile;
use reader::Reader;
use std::alloc::{Layout, alloc, dealloc};
use std::slice::from_raw_parts;

/// Everything about learning one handwriting. It ends with the worker.
#[derive(Default)]
pub struct Session {
    pages: Vec<Intake>, // photos that wait for the reader
    readers: Vec<Reader>, // for the pages, then for what the hand writes, if that is another language
    learner: Option<Learner>,
    problem: &'static str,
    profile: Option<Profile>,
}

/// Of a piece of memory for JavaScript.
fn layout(size: usize) -> Layout {
    Layout::from_size_align(size.max(1), 16).unwrap()
}

/// Memory for JavaScript to write into.
#[unsafe(no_mangle)]
pub extern "C" fn khatt_alloc(size: usize) -> *mut u8 {
    // SAFETY: the layout is never empty.
    unsafe { alloc(layout(size)) }
}

/// # Safety: `memory` came from `khatt_alloc(size)`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn khatt_free(memory: *mut u8, size: usize) {
    unsafe { dealloc(memory, layout(size)) }
}

#[unsafe(no_mangle)]
pub extern "C" fn learning_new() -> *mut Session {
    Box::into_raw(Box::default())
}

/// Another page of this size follows, in grey rows.
#[unsafe(no_mangle)]
pub extern "C" fn learning_page(session: &mut Session, height: usize, width: usize) {
    session.pages.push(Intake::new(height, width));
}

/// Rows of the last page.
///
/// # Safety: `grey` holds `size` bytes, which are whole rows.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn learning_rows(session: &mut Session, grey: *const u8, size: usize, width: usize) {
    let page = session.pages.last_mut().expect("rows belong to a page");
    unsafe { from_raw_parts(grey, size) }.chunks_exact(width).for_each(|row| page.add(row));
}

/// Takes a reader that browser/learning/build.py wrote: first the one for the pages, then, if the hand shall write another
/// language, the one for that. `language` is two letters, as in "ar". False if the files do not fit this program.
///
/// # Safety: each pointer is followed by its number of values. The weights stay in use and are never freed.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn learning_reader(session: &mut Session, language: *const u8, weights: *const u16, weight_count: usize,
                                         letters: *const u8, letters_size: usize) -> bool {
    let load = || {
        let text = |start, size| std::str::from_utf8(unsafe { from_raw_parts(start, size) }).ok();
        // The program for English will need its own kind of session from here on.
        let language = Language::named(text(language, 2)?)?;
        let network = Network::new(unsafe { from_raw_parts(weights, weight_count) })?;
        Reader::new(language, network, text(letters, letters_size)?)
    };
    let reader = load();
    let fits = reader.is_some();
    session.readers.extend(reader);
    fits
}

/// Takes the base font, after the readers. False if it is damaged, or if this hand cannot be learned from these pages.
///
/// # Safety: `font` is followed by this number of values.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn learning_font(session: &mut Session, font: *const i16, font_count: usize) -> bool {
    let mut readers = std::mem::take(&mut session.readers).into_iter();
    let font = BaseFont::new(unsafe { from_raw_parts(font, font_count) });
    session.learner = readers.next().zip(font).and_then(|(reader, font)| Learner::new(reader, readers.next(), font));
    session.learner.is_some()
}

/// Reads the first page that waits, and takes its letters apart. False if there is a problem.
///
/// # Safety: `text` holds `size` bytes of UTF-8.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn learning_read(session: &mut Session, text: *const u8, size: usize) -> bool {
    let grey = session.pages.remove(0).finished();
    let text = String::from_utf8_lossy(unsafe { from_raw_parts(text, size) });
    session.keep(|learner| learner.take_apart(grey, &text, &mut report)).is_some()
}

/// Makes the hand after the last page. False if there is a problem.
#[unsafe(no_mangle)]
pub extern "C" fn learning_finish(session: &mut Session) -> bool {
    session.profile = session.keep(|learner| {
        let mut hand = learner.finish(&mut report)?;
        Ok(profile::write(&mut hand, &learner.font))
    });
    session.profile.is_some()
}

impl Session {
    /// Does a step, and keeps the problem for JavaScript.
    fn keep<T>(&mut self, step: impl FnOnce(&mut Learner) -> Result<T, &'static str>) -> Option<T> {
        step(self.learner.as_mut().expect("the reader was loaded")).map_err(|problem| self.problem = problem).ok()
    }

    fn result(&self, which: usize) -> (*const u8, usize) {
        let bytes = match (which, &self.profile) {
            (0, _) => self.problem.as_bytes(),
            (1, Some(profile)) => profile.text.as_bytes(),
            (2, Some(profile)) => return (profile.places.as_ptr().cast(), 4 * profile.places.len()),
            (3, Some(profile)) => &profile.ink,
            _ => &[],
        };
        (bytes.as_ptr(), bytes.len())
    }
}

/// What came out: 0 the code of the problem, 1 profile.json, 2 number, height and width of each picture, 3 the pictures.
#[unsafe(no_mangle)]
pub extern "C" fn learning_result(session: &Session, which: usize) -> *const u8 {
    session.result(which).0
}

/// Its size in bytes.
#[unsafe(no_mangle)]
pub extern "C" fn learning_result_size(session: &Session, which: usize) -> usize {
    session.result(which).1
}

fn report(done: f64) {
    #[link(wasm_import_module = "env")]
    unsafe extern "C" {
        safe fn progress(done: f64);
    }
    progress(done);
}
