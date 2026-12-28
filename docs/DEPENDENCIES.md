# Dependencies

Python packages are pinned in `uv.lock`. The web page uses no libraries, fonts or scripts from outside.

## App

| Dependency | Why | Licence |
|---|---|---|
| aiohttp | Web server, WebSocket and uploads in one package; at least 3.14, for `web.RequestKey` | Apache 2.0 and MIT |
| numpy | Audio samples and page pictures as arrays | BSD-3-Clause |
| pillow | Checks and decodes uploaded pictures; draws the stand-in handwriting of the tests | MIT-CMU |
| opencv-python-headless | Cleans page pictures and warps ink | Apache 2.0 |
| onnxruntime | Runs the handwriting reader while a handwriting is learned. Smaller and faster than torch. Brings flatbuffers (Apache 2.0) and protobuf (BSD-3-Clause) | MIT |
| safetensors | Loads model weights without pickle | Apache 2.0 |
| TinyASR, commit 39021c5, code and the packs for Arabic, English and Urdu | Live speech recognition. Installed by `uv run python -m khatt.speech.setup` | GPL-3.0-or-later: passing the app on means offering its source under the GPL |
| Silero VAD, inside TinyASR's repository | Detects speech | MIT |
| Rust toolchain (cargo) | Setup only: builds TinyASR | Apache 2.0 and MIT |
| uharfbuzz | Joined letter forms of the fallback font | Apache 2.0 |

## Setup only

In the group `setup` of `pyproject.toml`, which the group `dev` includes. The server's image has neither.

| Dependency | Why | Licence |
|---|---|---|
| torch, CPU build | Converts the downloaded handwriting reader and the harakat model. Comes from the `pytorch-cpu` index, which leaves out several GB of CUDA libraries | BSD-3-Clause |
| onnx | torch needs it to write the converted reader. Brings ml-dtypes (Apache 2.0) | Apache 2.0 |

## Fonts and models

| Item | Why | Licence |
|---|---|---|
| Playpen Sans Arabic, in `khatt/handwriting/fonts/` | Letters that the user's page does not contain | SIL OFL 1.1 |
| Model `rakansuliman/arabic-htr-small`, 81 MB, downloaded once and converted to `reader.onnx` by `uv run python -m khatt.handwriting.download` | Finds the letters on the user's page | **No licence stated.** Private use only for now; must not be redistributed |
| Model Ichkil v0.3.0 (`ichkil/ichkil`), 22 MB, installed by `uv run python -m khatt.harakat.setup` | Adds harakat | MIT, stated by its author. Part of its training text is non-commercial: see `docs/tickets/H2.md` |
| Two recordings in `web/engine/samples/`, from Google's FLEURS | Speech for the device test page | CC BY 4.0 |

The program for the browser in `models/browser/` (not in git) is TinyASR (GPL-3.0-or-later) and Khatt's own code. Its source is offered
beside it on the test page. Only building it needs Rust nightly 2026-12-15, kept apart from the user's own Rust: see `browser/README.md`.

The page asks for the installed font Noto Naskh Arabic and falls back to any Arabic font.
The stand-in handwriting uses Fedora's PakType Naskh, Droid Kufi, Vazirmatn and Noto Naskh; only the tests use it.

## Tests only

| Dependency | Why | Licence |
|---|---|---|
| pytest | Runs the tests | MIT |
| pytest-aiohttp | Starts the server inside a test | Apache 2.0 |
| playwright | Drives a real Firefox | Apache 2.0 |
| Firefox, Playwright's build, in `tests/browser/.browsers/` (not in git) | The browser under test | MPL 2.0 |

Install that Firefox once, from the project folder (no system packages):
`PLAYWRIGHT_BROWSERS_PATH=$PWD/tests/browser/.browsers uv run playwright install firefox`

The packages for judging the results (`evaluation/`) are listed in `docs/tickets/R3.md`.
