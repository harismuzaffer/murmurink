# Dependencies

Python packages are pinned in `uv.lock`. The web page uses no libraries or scripts from outside. Its fonts come from Murmurink's own server.

## App

| Dependency | Why | Licence |
|---|---|---|
| aiohttp | Web server, WebSocket and uploads in one package; at least 3.14, for `web.RequestKey` | Apache 2.0 and MIT |
| numpy | Audio samples and page pictures as arrays | BSD-3-Clause |
| pillow | Checks and decodes uploaded pictures; draws the stand-in handwriting of the tests | MIT-CMU |
| opencv-python-headless | Cleans page pictures and warps ink | Apache 2.0 |
| onnxruntime | Runs the handwriting reader while a handwriting is learned. Smaller and faster than torch. Brings flatbuffers (Apache 2.0) and protobuf (BSD-3-Clause) | MIT |
| safetensors | Loads model weights without pickle | Apache 2.0 |
| TinyASR, commit 39021c5, code and the packs for Arabic, English and Urdu | Live speech recognition. Installed by `uv run python -m murmurink.speech.setup` | GPL-3.0-or-later: passing the app on means offering its source under the GPL |
| tinylid, 4 MB, from the same commit of TinyASR's repository, in `models/speech/tinylid/` | Names the language of a phrase, so that Murmurink notices when somebody goes over to another. Installed by the same command | GPL-3.0-or-later, like TinyASR; the licence is beside it |
| Silero VAD, inside TinyASR's repository | Detects speech | MIT |
| Rust toolchain (cargo) | Setup only: builds TinyASR | Apache 2.0 and MIT |
| uharfbuzz | Joined letter forms of the fallback font | Apache 2.0 |

## Setup only

In the group `setup` of `pyproject.toml`, which the group `dev` includes. The server's image has neither.

| Dependency | Why | Licence |
|---|---|---|
| torch, CPU build | Converts the downloaded handwriting reader and the harakat model. Comes from the `pytorch-cpu` index, which leaves out several GB of CUDA libraries | BSD-3-Clause |
| onnx | torch needs it to write the converted reader, and the English reader is made smaller with it. Brings ml-dtypes (Apache 2.0) | Apache 2.0 |

## Fonts and models

| Item | Why | Licence |
|---|---|---|
| Playpen Sans Arabic, in `murmurink/handwriting/fonts/` | Letters that the user's page does not contain | SIL OFL 1.1 |
| Model `rakansuliman/arabic-htr-small`, 81 MB, downloaded once and converted to `reader.onnx` by `uv run python -m murmurink.handwriting.download` | Finds the letters on the user's page | **No licence stated.** Private use only for now; must not be redistributed |
| The same reader with 16-bit weights, 38 MB to download, in `models/browser-learning/` (not in git), made by `browser/learning/build.py` | Finds the letters when a handwriting is learned in the browser | As above. The website hands it to every browser that learns an Arabic handwriting |
| Model PP-OCRv6 small recognition (`PaddlePaddle/PP-OCRv6_small_rec_onnx`), 21 MB, downloaded once and made into `models/handwriting/english-reader/reader.onnx` (6.1 MB: English letters only, 16-bit weights) by `uv run python -m murmurink.handwriting.download` | Finds the letters on a page in English | Apache 2.0 |
| Model `loay/pg-ocr-urdu-v1`, 16-bit weights, 36 MB, downloaded once to `models/handwriting/urdu-reader/` by `uv run python -m murmurink.handwriting.download` | Finds the letters on a page in Urdu | Apache 2.0; its author does not name the training data |
| Word list `murmurink/handwriting/common_words_urdu.txt`, common words counted in NUST-UHWR (its author to confirm), and everyday ones | Trial words when an Urdu handwriting is learned | The data set is CC BY 4.0 |
| Word list `murmurink/handwriting/english/words.txt`, 64,268 words, made by `tools/make_english_words.py` from 12dicts 6.0.2 (`3of6all.txt`) and own names | Corrects what the reader sees on a page in English | Public domain, stated by its author Alan Beale |
| Model Ichkil v0.3.0 (`ichkil/ichkil`), 22 MB, installed by `uv run python -m murmurink.harakat.setup` | Adds harakat | MIT, stated by its author. Part of its training text is non-commercial: see `docs/tickets/H2.md` |
| Two recordings in `web/engine/samples/`, from Google's FLEURS | Speech for the device test page | CC BY 4.0 |

The program for the browser in `models/browser/` (not in git) is TinyASR (GPL-3.0-or-later) and Murmurink's own code. Its source is offered
beside it on the test page. Only building it needs Rust nightly 2026-12-15, kept apart from the user's own Rust: see `browser/README.md`.

The ready-made styles, in `web/fonts/`. They are smaller copies in WOFF2, made by `tools/make_web_fonts.py`, with the licence beside
each. Every licence was also checked in the font's own source project.

| Style | Font | Size | Source | Licence |
|---|---|---|---|---|
| Naskh | Amiri 1.002 | 82 KB | github.com/aliftype/amiri | SIL OFL 1.1 |
| Ruqaa | Aref Ruqaa 1.003 | 42 KB | github.com/aliftype/aref-ruqaa | SIL OFL 1.1 |
| Nastaliq | Noto Nastaliq Urdu 3.009 | 126 KB | github.com/notofonts/nastaliq | SIL OFL 1.1 |
| Quick | Caveat 2.000 | 52 KB | github.com/googlefonts/caveat | SIL OFL 1.1 |
| Joined | Homemade Apple | 48 KB | github.com/googlefonts/homemadeapple | Apache 2.0 |
| Print | Mynerve 1.000 | 53 KB | github.com/googlefonts/MyNerve | SIL OFL 1.1 |

`khatt-line.woff2` is Murmurink's own and has only a space. fontTools (MIT) makes the files and is needed only when a font changes.

While a style is loading, the page asks for the installed font Noto Naskh Arabic and falls back to any Arabic font.
The stand-in handwriting uses Fedora's PakType Naskh, Droid Kufi, Vazirmatn and Noto Naskh; only the tests use it.

## The Android app

| Dependency | Why | Licence |
|---|---|---|
| androidx.activity 1.13.0, androidx.core 1.19.0 | Results of other apps, "back", edges of the screen, lending a photo file to the camera | Apache 2.0 |
| androidx.webkit 1.18.0 | Messages between the page and the app | Apache 2.0 |
| Kotlin standard library, comes with the Android plugin 9.4.0 | The app is written in Kotlin | Apache 2.0 |
| serde_json 1.0.157 with serde_core, itoa, memchr and zmij | The native engine reads and writes its messages with it; since O3 also the browser's, for recordings that follow the speaker | MIT or Apache 2.0 (memchr also Unlicense) |

To build: JDK 21, Android SDK, NDK 30.0.16248370, Gradle 9.7.1, Rust with the target for Android. To test: androidx.test, uiautomator
(Apache 2.0) and JUnit 4 (EPL 1.0). The recogniser, the reader and the models are the same as for the browser.

## Tests only

| Dependency | Why | Licence |
|---|---|---|
| pytest | Runs the tests | MIT |
| pytest-aiohttp | Starts the server inside a test | Apache 2.0 |
| playwright | Drives a real Firefox | Apache 2.0 |
| Firefox, Playwright's build, in `tests/browser/.browsers/` (not in git) | The browser under test | MPL 2.0 |

Install that Firefox once, from the project folder (no system packages):
`PLAYWRIGHT_BROWSERS_PATH=$PWD/tests/browser/.browsers uv run playwright install firefox`
To test the page as the Android app shows it: `KHATT_CHROMIUM=<a Chromium program> uv run pytest tests/browser/test_phone.py`.

The packages for judging the results (`evaluation/`) are listed in `docs/tickets/R3.md`.
