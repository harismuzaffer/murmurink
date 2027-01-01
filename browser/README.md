# The recogniser and the harakat for the browser

`uv run python browser/build.py` builds `models/browser/` (not in git) from what `murmurink.speech.setup` and
`murmurink.harakat.setup` have installed. It took 5.5 minutes on the busy laptop and uses no network.

- `browser.patch`: goes on top of `murmurink/speech/tinyasr.patch`. Reads the language pack piece by piece from the page, and
  adds a multiplication for x86 processors that gives the same results. Also keeps words from being written twice at the end of a
  sentence or at a cut (`docs/tickets/A1.md`); the server's recogniser does not have that yet.
- `port/`: the few functions that the page calls. `build.py` adds the rules for following a speaker into another language, which are
  those of the Android app: `following.rs`, `reading.rs` and `messages.rs` in `android/engine/rust/engine/src/`.
  `harakat/`: `murmurink/harakat/network.py` once more, in Rust.
- The JavaScript is in `web/engine/`, the tests in `tests/engine/`.

## Toolchain, in a folder of its own

Set these before every command here, the build included; otherwise rustup changes the toolchains of the user:

    export RUSTUP_HOME=/some/folder/rustup CARGO_HOME=/some/folder/cargo RUSTUP_AUTO_INSTALL=0
    export PATH=$CARGO_HOME/bin:$PATH

Then, with network, once: stable Rust and `nightly-2026-12-15` (only it can build the standard library with threads), for both
the target `wasm32-unknown-unknown`, for the nightly also the component `rust-src`; then `cargo +nightly-2026-12-15 fetch`
in `$RUSTUP_HOME/toolchains/nightly-2026-12-15-*/lib/rustlib/src/rust/library`. `serde_json` must be in the same `CARGO_HOME`:
`android/engine/build.py`, run once with network, fetches the same versions (both `Cargo.lock` files name them).

## Licences

| Part | Licence |
|---|---|
| TinyASR, code and language packs; `browser.patch`; `port/`; `web/engine/threads.js`, which follows its web demo | GPL-3.0-or-later |
| Silero VAD (`voice`); `serde_json` and what it needs | MIT |
| tinylid (`detector`) | as TinyASR |
| Ichkil harakat model (`harakat`, `characters`) | MIT |
| Recordings in `web/engine/samples/` (FLEURS) | CC BY 4.0 |

Serving these files to a browser gives the visitor a copy. `engine-source.tar.gz` therefore holds the source code and is linked
on the test page. What the GPL means for the rest of Murmurink is open: see `docs/tickets/D1.md`.
