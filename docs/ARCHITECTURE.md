# Architecture (ticket D1)

One local Python program serves a web page on `127.0.0.1` only. Nothing leaves the laptop.

```
browser microphone --16 kHz mono PCM, 20 ms chunks, WebSocket--> speech engine
speech engine --words so far--> handwriting renderer --word images--> browser page
```

## Modules (`khatt/`, Python 3.12)

| Module | Job | Interface | Ticket |
|---|---|---|---|
| `khatt/speech/` | Live recognition | `SpeechEngine.open() -> Session`; `Session.feed(pcm: float32 array) -> Transcript or None`; `Session.finish() -> Transcript` | B1 |
| `khatt/handwriting/` | Page to profile, text to ink | `learn(pages, texts, progress) -> Profile`; `Profile.save(folder)` / `load(folder)`; `Profile.draw_word(word, seed) -> WordInk` | B2, B3 |
| `khatt/server/` | HTTP, WebSocket, saved handwritings | uses only the interfaces above | B4 |
| `web/` | Page: plain HTML, CSS and JavaScript, no build step | the WebSocket messages below | B4 |

- `Transcript`: `settled: list[str]` (will not change) and `newest: list[str]` (may still change).
- `WordInk`: transparent PNG bytes, width, height, `baseline` (pixels from the top), and advance width.
- The same word with the same seed gives the same ink, so settled words never redraw or jump.

## WebSocket `/ws/dictate`

- Browser sends: JSON `{"type":"start","handwriting":"<id or null>"}`, then binary little-endian int16 PCM, then `{"type":"stop"}`.
- Server sends: `{"type":"text","settled_from":n,"words":[{"id","text","settled","ink"}],"final":bool}`,
  holding only words from index `n` on. `ink` is an image reference, or null for the standard font.
- Errors: `{"type":"error","code","message"}` with a message a user can act on.

## Rules
- Text must never wait for ink: if drawing is late, show the word in the standard font and swap it.
- Speech work runs off the server's event loop, so audio is never blocked.
- Uploads: images only, size and dimension limits, decoded safely, stored under `data/handwritings/<id>/`.
- Refuse WebSocket and HTTP requests whose Host or Origin is not this local app.

## Amendments after B4 (22:38, accepted by the orchestrator)
The types in `khatt/speech/__init__.py` and `khatt/handwriting/__init__.py` are the source of truth.
- `ink` is `{src, width, height, baseline, advance, line_height}` or null. `Profile` has `line_height`.
- `WordInk`'s right edge is where the word starts; `advance` leaves out the space after the word.
- `learn` gets upright greyscale uint8 pages. `progress` may raise to cancel. Unusable pages raise `PageProblem`.
- `settled_from` is the first word that differs from the last message.
- `Session` has no close: native memory must be freed when the object is deleted. Calls may come from different threads.
- Settled words are never corrected, not even by `finish()`. After `final: true`, only late ink may follow.

## Adding pages to a saved handwriting
- `POST /api/handwritings/<id>/pages` takes the same form as `/api/learn` and starts a normal learning job, from the saved pages
  first and then the new ones. `POST /api/learn/<job>/replace` puts the result in place; `DELETE /api/learn/<job>` keeps the old
  version. Until `replace` nothing on the disk changes, and the preview is drawn under the job's id.
- Page numbers in problems count the saved pages first. `saved: true` marks a problem with one of those.
- `replace` writes the whole new version to `.<id>`, flushes it, and renames it to `.<id>.new`. Then the old folder is renamed to
  `.<id>`, the new one to `<id>`, and the old one is removed. The next start finishes a replacement that a crash interrupted, so
  there is always one complete version. `meta.json` is read again just before, so a rename in another tab is kept.
- Each replacement gives the handwriting a new `revision` (in `meta.json`), which is part of every ink address. Browsers may
  therefore keep ink for good. An address with an old revision answers 404.
- A handwriting without its `page_N.png` files is refused (`photos_missing`): learning from the new pages alone would lose the rest.

## The look of the page
- `web/look.js` holds the choices of the "Page" menu, keeps them in `localStorage` (`khatt-page`) and writes them as data attributes
  on `#sheet`. `style.css` turns them into sizes and colours: `--size` is the writing, `--pitch` the distance between two lines.
- Ink pictures come from the server as they were written. A colour is an SVG filter over the picture (`index.html`), so no picture
  is drawn or loaded again. A dark background always uses light ink.
- `paper.toPicture()` reads the same CSS values. The colours of the filters are the same as `--one-ink`: change both together.

## Layout, editing, harakat and languages (contract for tickets E1, S1, H2; the orchestrator owns this section)
**Text of the page.** Plain text is the saved and copied form: `\n` ends a line, an empty line separates paragraphs, and a line
that starts with `# ` is a title. Text saved by older versions (no line breaks) stays valid.

**Start message** gains optional fields; a missing one means the default, so old pages keep working:
`{"type":"start","handwriting":…, "language":"ar"|"en"|"ur" (ar), "harakat":bool (false)}`.

**Layout is made by hand only**, with buttons and keys on the page, also while speaking. There are no spoken commands: the user
decided this, because a command could swallow words that were meant for the page. So the server knows nothing about layout, and
text messages keep their old form. The page puts a break or title that is chosen while speaking after the words now shown.

**Harakat** come later than the words, because they depend on the whole phrase. They never change letters, only add marks:
`{"type":"harakat","from":n,"words":[{"id","text","ink"}]}` for words that are settled. A message
may repeat words of the current sentence with other marks, never those of an earlier one, and may come after `final: true`. A word that the user has edited keeps the
user's version. `POST /api/harakat {"words":[…]} -> {"words":[…]}` does the same for text that is already on the page (200 words at most).
Python side: `khatt/harakat/` with `load() -> Vowels` and `Vowels.add(words: list[str]) -> list[str]`: same length, and removing the
harakat gives the input back exactly. `installed() -> bool`; without the model the option is hidden, not broken.

**Languages.** `GET /api/abilities -> {"languages":["ar",…],"harakat":bool}` says what is installed. Words the handwriting cannot
write have `ink: null` and are shown in a normal font. A dictation in English or Urdu gets no ink at all, and the page shows a line
of Urdu in the normal font as a whole, because a mix looks untidy. Harakat are for Arabic only.

**Editing while speaking.** Settled words belong to the page: the user may change, remove or add any of them, also during a
dictation. Words that are not settled are locked. Server word ids keep counting recognised words, whatever the user edits, so
the page keeps its own link between an id and what now stands on the page.

| Ticket | Owner of |
|---|---|
| E1 | `web/`, `tests/browser/` |
| S1 | `khatt/speech/`, `khatt/server/`, `deploy/`, `tests/*.py`, `tests/speech/` |
| H2 | `khatt/harakat/`, `khatt/handwriting/`, `tests/harakat/`, `tests/handwriting/` |

## Fixes: known phrases, own words and slips (contract for tickets S2, W2, F2, E2; the orchestrator owns this section)
The recogniser's words stay as they are: settled words still never change in `text` messages. Improvements come as separate messages,
like harakat, so that they never delay a word and the user can always go back.
- Types: `Heard` and `Fix` in `khatt/fixes/__init__.py`. Each finder is a plain function without side effects:
  `khatt/fixes/phrases.py`: `find(words: list[Heard], language: str, own_words: list[OwnWord]) -> list[Fix]` (W2), with `OwnWord(text, heard)`;
  `khatt/fixes/slips.py`: `find(words: list[Heard], language: str) -> list[Fix]` (F2). They get the settled words of the recording,
  or of its last part, and are called again when more settle. The server drops fixes that it has sent or that overlap an earlier one.
- Message: `{"type":"fix","from":n,"to":m,"text":"…","sure":bool,"reason":"phrase"|"own_word"|"slip"}` for the settled word ids n to m-1.
  The page applies a sure one at once, visibly and with one-press undo; it marks an unsure one, and a press accepts or dismisses it.
  A fix that touches a word which the user has edited or removed is ignored.
- Start message: `"fixes": bool` (true). `GET /api/abilities` gains `"fixes": true`.
- Own words: `GET /api/words -> {"words":[{"text":"…","heard":["…"]}]}` and `PUT /api/words` with the same form, which replaces the list.
  `text` is how to write it, `heard` how the recogniser wrote it before (may be empty). Kept in `data/words.json`; limits on size.
  When the user corrects a word by hand, the page may offer to remember it.
- Harakat are computed for the words as they stand after sure fixes. A word inside a sure fix comes in a `harakat` message as
  `{"id":n,"part":p,"text","ink"}`: n is the fix's `from`, p counts the words of its text from 0, also when their number is unchanged.
  Other words have no `part` and keep their id; a removed range gets none. The page ignores entries with `part` for a fix that the
  user has undone, and may ask `POST /api/harakat` for the original words.
- A `fix` message, sure or not, also has `"words":[{"text","ink"}]`: its text word by word, with ink as in `text` messages
  (`null` where the handwriting cannot write it, empty list for a removal). So an accepted word is drawn without asking again.
- Order on the socket: `text` with the words settled, then `fix`, then `harakat`. The last two may come after `final: true`.
- `PUT /api/words` answers with the cleaned list. At most 500 entries, `text` 1-60 characters, at most 10 `heard` of 1-60 characters;
  otherwise 400 `bad_own_words`.

| Ticket | Owner of |
|---|---|
| S2 | `khatt/server/`, `khatt/speech/`, `khatt/harakat/`, `tests/*.py`, `tests/speech/`, `tests/harakat/`: harakat after a pause and faster; messages, own words |
| W2 | `khatt/fixes/phrases.py` and its data, `tests/fixes/test_phrases.py` |
| F2 | `khatt/fixes/slips.py` and its data, `tests/fixes/test_slips.py` |
| E2 | `web/`, `tests/browser/` |
| M2 | research only, scratch folder and `docs/research/mixed-languages.md` |
