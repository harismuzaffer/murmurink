# The native engine of the Android app

Speech in three languages, following the speaker into another one, harakat, and learning a handwriting, as one library
without Java. `docs/ANDROID.md` has the decisions, `docs/tickets/A1.md` the measurements.

- `rust/engine/`: the library. `rust/harakat/` and `rust/learning/`: small covers around the code of `browser/`.
- `tinyasr.patch`: goes on top of `murmurink/speech/tinyasr.patch` and `browser/browser.patch`. `learning.patch`: the multiplication of
  `browser/learning/src/kernel.rs` for ARM and x86, which exists there for WebAssembly only.
- `kotlin/`: the class `NativeEngine`. `build.py` builds everything into `build/` (not in git). `phone-speed.sh` compares two paces on a phone.
- The page's side is `web/engine/native-*.js`, the tests are in `tests/android/engine/`.

## Where the rules live
In `web/engine/` (JavaScript), once: settling (`settling.js`), when is read again and how much (`pace.js`, with the app's settings in `native-pace.js`), which words get harakat, what
a photo must be. The native side gets the pace, computes, and says what it heard. Reasons: the browser has these rules there
already with tests against Python; and a change reaches website and app together.
Two rules came with this engine: the part of `murmurink/speech/noticing.py` that listens (`following.rs`: it looks at the sound
ten times a second, so it must be beside it), and the part that shows words (`web/engine/following.js`). The browser has both too: `browser/build.py` takes `following.rs`, `reading.rs` and `messages.rs` from here.

## Building
Rust as in `browser/README.md`, with the target `aarch64-linux-android`, and the Android NDK (version 27 or newer):

    export RUSTUP_HOME=/some/folder/rustup CARGO_HOME=/some/folder/cargo RUSTUP_AUTO_INSTALL=0 ANDROID_NDK_HOME=/path/to/ndk
    uv run python android/engine/build.py              # or only: host, programs, models

The app needs `kotlin/` as a source folder, `build/jniLibs/` as its native libraries, and the content of `build/models/`: either stored
uncompressed in the app, where `NativeEngine` reads it in place (path, offset and length of each file), or in a folder on the phone.

The tests refuse a `khatt-engine` that is older than its sources: `build/sources.txt` holds their checksum.

## Messages
Texts in JSON. A question has a number `call`, and its answer `{"type":"done","call","result"}` or
`{"type":"failed","call","code","reason","page"}`. Codes: `bad_request` (a mistake of the page), `file_damaged`, `engine_broken` (a panic; the engine
goes on), `stopped`, and those of learning in `docs/tickets/O2.md`.

| To the engine | Answer |
|---|---|
| `abilities` | `{languages, harakat, notice, learning, hands}`, by the files that are there; `hands`: the languages whose handwriting can be learned |
| `load` `language` | `{ms, memory}`. Otherwise a language is loaded when it is first needed |
| `unload` | gives the memory of speech back |
| `start` `recording`, `language`, `expected`, `pace`; with `others` (`{en:[…],ur:[…]}`) it follows the speaker | |
| ArrayBuffer: 16-bit samples at 16 kHz | `heard` with `events`, `seconds`, `samples`, `readings`, `hold`, `ms`, `memory` |
| `pace` | |
| `stop` | `finished` with the last `events` |
| `cancel` | |
| `load-harakat` | the number of each character |
| `marks` `texts`: lists of these numbers | lists of marks |
| `learn` `texts`, one for each page; `language` of the pages (`ar` or `ur`; without it `ar`), `writes` if the hand shall write another one | `progress` with `share`, then `{profile, places, ink}` (`ink` as base64) |
| `page` `height`, `width`; then again and again `rows` and an ArrayBuffer with whole grey rows | |
| `read`: all photos are there | |
| `stop-learning` | |

`events` are those of TinyASR (`events_json` in its `ffi.rs`), and `{"type":"turn","language","start"}`: the phrase from second `start` on is read again
in this language, and all words after it count from there. `hold`: words that end after this second must not settle yet.

## Threads
One for speech, one for harakat, one for learning while it lasts, and one of Kotlin's that hands over the answers. Speech computes on
two that stay off the slowest cores (`cores.rs`), or one if all cores are equal; learning on four. A panic is caught in each of them and becomes an answer. Only a lack of memory ends the app.

## Licence
TinyASR and so this library: GPL-3.0-or-later. Whoever gets the app must be offered its source. `serde_json` and what it needs
(`serde_core`, `itoa`, `memchr`, `zmij`): MIT, or MIT and others by choice. The reader of learning states no licence (`docs/tickets/O2.md`).
