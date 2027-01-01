# The Android app: plan and shared rules

A real app, offline, without login. Its screens are the page in `web/`, shown in a WebView; the recogniser runs as native code.
Decided by the user on 29 December 2026.

## Fixed decisions
- Folder `android/`, Kotlin, Gradle. Application id `xyz.murmurink.app`, name "Murmurink". At least Android 10 (API 29).
- **No INTERNET permission.** The first version carries all models in the app (ar, en, ur, harakat, learning), so "offline" can be proved.
  Downloading languages when first chosen comes later.
- The page is served from the app's own files at `https://appassets.androidplatform.net/` (WebViewAssetLoader), a secure origin.
- Expected, to be checked first: a WebView has no cross-origin isolation, so WebAssembly gets one thread there. Speech, harakat and
  learning therefore run natively; drawing, corrections and storage stay the JavaScript of `web/engine/` (O1).
- The page records the sound (`web/microphone.js`) and hands over the same 16 kHz int16 chunks as to the server.
- Built for `arm64-v8a` (phones) and `x86_64` (emulator). Processor features (sdot, i8mm) are chosen while running, never assumed.
- One source for everything: the website must go on working exactly as before.

## Parts
| Ticket | Owns | Task |
|---|---|---|
| A1 | `android/engine/` (Rust, its build script, Kotlin class), `web/engine/native-*.js`, `tests/android/engine/` | Native engine and its bridge |
| A2 | the rest of `android/`, `tests/android/app/` | The app around it |
| A3 | `web/` except `web/engine/native-*.js`, the export route in `murmurink/server/` | The page without a server |

## The seams
1. **Kotlin to engine (A1 writes, A2 calls), package `xyz.murmurink.engine`:**
   `class NativeEngine(models: File, reply: (String) -> Unit)`, `fun message(json: String)`, `fun sound(pcm: ByteArray)`, `fun close()`.
   `message` and `sound` return at once; the work is on the engine's own threads; `reply` may come from any thread.
2. **Page to Kotlin (A2 writes the listener, A1 the JavaScript):** `WebViewCompat.addWebMessageListener`, object name `khattNative`, only
   for the app's own origin. Text goes to `message`, an ArrayBuffer to `sound`, every reply comes back as text. If a WebView cannot send
   ArrayBuffers, A1 and A2 agree on a replacement and note it here.
3. **Page to engine (A1 writes, A3 calls):** `web/engine/native-engine.js` offers the same methods and messages as `BrowserEngine` in
   `web/engine/browser-engine.js` as `DeviceMurmurink` uses it; for learning, `learnHandwriting` with the interface in `docs/tickets/O2.md`.
4. **Which one is used (A3):** `window.khattNative` exists: native engine. Otherwise the server, as today. The browser's own offline
   version goes through the same place later and must stay possible.
5. **Files out and in (A2, called by A3):** choosing photos and backups is the normal `<input type="file">`. For saving, the message
   `{"type":"save","name":…,"data":base64}` on a second object `khattApp` opens Android's "save as"; answer `{"type":"saved"}`,
   `{"type":"cancelled"}` or `{"type":"failed"}`.

## Rules for every agent
- Work in your own copy, `~/.cache/khatt-scratch/android/<ticket>/`, never in the project folder. Write only the files that your part owns.
  A needed change elsewhere goes into your ticket. Your log: `docs/tickets/<ticket>.md` in your copy, short.
- No commit, no push, no sudo, no system packages, no money, no accounts. Never touch `data/`, port 8765, `~/.rustup`, `~/.cargo`, or the
  user's other projects (reading their Gradle versions is fine). Rust as in `browser/README.md`.
- Nothing personal in code, requests, or tests; no mention of AI tools. The user's page photos are never used: only public pages.
- `nice`, at most 4 processes each, Gradle at most 2 GB. Other agents work beside you. When the orchestrator asks for quiet, stop computing.
- Slow commands: split into independent parts; measuring scripts take about a minute. Do not measure more than the decision needs.
- A new dependency needs a reason and a licence, listed for `docs/DEPENDENCIES.md` in your ticket.
- "Works" only for what was run. An emulator says nothing about speed on a phone. A skipped test is not a passed one.
- Readable code, short comments that say why, simple English. Hand over early: a small thing that runs first, then the rest.

## Details of the seams, proposed by A3 and accepted
**`web/engine/native-engine.js` (A1)** has four exports; `web/engine/browser-parts.js` (A3) has the same four for the browser.
- `abilities()`: Promise of `{ languages, harakat, notice }`. Without `notice` the switch "Follow my language" is not shown.
- `loadEngine({ language, onProgress })`: Promise of an engine with `connect({ onWork, onTranscript })` and `close()`, as `BrowserEngine`.
  Start message `{type:"start", language, expected:[…], notice:bool, others:{en:[…],ur:[…]}}`, then ArrayBuffers, then `{type:"stop"}`.
  Words come only through `onTranscript(transcript, isFinal)`: `{ settled, newest, times }`, with notice also `languages` and `language`, as the
  Python `Transcript`. The final one comes before `onclose`. `onmessage` brings `working`, `please_stop`, `error`.
- `addHarakat(words)`: Promise of as many words.
- `learnHandwriting(pages, { onProgress, signal })`, as in `docs/tickets/O2.md`.

**The app (A2)**
- `web/` at `/static/…`, `web/index.html` at `/`; the Content-Security-Policy of `HEADERS` in `murmurink/server/app.py`.
- The WebView must be Chrome 125 or newer: check at start and ask for an update of "Android System WebView" otherwise.
- Android pads the WebView by system bars, cutout and keyboard; window background `#e4e2de`; `textZoom` 100.
- `khattApp` also saves pictures (`murmurink.png`), not only backups (`*.murmurink`). The backup field has no `accept`; photos have one and `multiple`.
- Back button: `window.khattBack()` closes the open menu or dialog and returns true, or false if nothing was open.

## Testing (decision of the user, 29 December 2026)
No emulator: it is too slow. Android tests run on the user's own phone, by cable, when the orchestrator says that it is connected; only the arm64 build is
made. Only Murmurink and its test package may be touched there. Tests use a separate application id, so that they never clear the user's own data.
