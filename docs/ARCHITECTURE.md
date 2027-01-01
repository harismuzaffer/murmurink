# Architecture

Murmurink runs in three ways, with the same page (`web/`):

- **On your own computer:** one Python program serves the page on `127.0.0.1` and does the work. Most of this file describes this.
- **On the website** (`--on-device`): the server only hands out files, and `web/engine/` does the work in the browser. See `docs/tickets/O3.md`.
- **In the Android app:** the page is inside the app, and a native engine does the work. See `docs/ANDROID.md`.

Speech, text, photos and handwriting never leave the device. With the Python program:

```
browser microphone --16 kHz mono PCM, 20 ms chunks, WebSocket--> speech engine
speech engine --words so far--> handwriting renderer --word images--> browser page
```

## Modules (`murmurink/`, Python 3.12)

| Module | Job | Interface | Ticket |
|---|---|---|---|
| `murmurink/speech/` | Live recognition | `SpeechEngine.open() -> Session`; `Session.feed(pcm: float32 array) -> Transcript or None`; `Session.finish() -> Transcript` | B1 |
| `murmurink/handwriting/` | Page to profile, text to ink | `learn(pages, texts, progress) -> Profile`; `Profile.save(folder)` / `load(folder)`; `Profile.draw_word(word, seed) -> WordInk` | B2, B3 |
| `murmurink/server/` | HTTP, WebSocket, saved handwritings | uses only the interfaces above | B4 |
| `murmurink/accounts/` | Login, invitations, limits; only with `--accounts` | docstring of `__init__.py` | L1 |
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
- Uploads: images only, size and dimension limits, decoded safely, never stored.
- Refuse WebSocket and HTTP requests whose Host or Origin is not this local app.

## Amendments after B4 (22:38, accepted by the orchestrator)
The types in `murmurink/speech/__init__.py` and `murmurink/handwriting/__init__.py` are the source of truth.
- `ink` is `{src, width, height, baseline, advance, line_height}` or null. `Profile` has `line_height`.
- `WordInk`'s right edge is where the word starts; `advance` leaves out the space after the word.
- `learn` gets upright greyscale uint8 pages. `progress` may raise to cancel. Unusable pages raise `PageProblem`.
- `settled_from` is the first word that differs from the last message.
- `Session` has no close: native memory must be freed when the object is deleted. Calls may come from different threads.
- Settled words are never corrected, not even by `finish()`. After `final: true`, only late ink may follow.

## Saved handwritings and photos (H3)
- A saved handwriting never changes, except its name. On the disk: `ink.npz`, `profile.json`, and `meta.json` with `name`, `created`
  and `pages` (a count). Photos and the texts of pages are only in memory, and are dropped when learning ends, before the preview.
- A preview that nobody asks about for 30 minutes is dropped; the page asks every 5 minutes while it is open.
- Older handwritings may have `page_N.png`, `texts` and a `revision` (part of the ink addresses). They keep working and the program
  never removes these. A replacement that an older version left unfinished (`.<id>.new`) is still finished at the start.

## Handwritings for more than one language
- A handwriting is for the language of its pages. `learn(pages, texts, progress, language="ar")` gets it, `Profile.language` says it, and
  `method.languages()` lists what can be learned. `GET /api/abilities` gains `"hands": ["ar","en","ur"]`, those whose reader is installed; without it only Arabic is offered.
- `POST /api/learn` has a form field `language` (`ar`). `profile.json` and `meta.json`, also in a backup, have `"language"`; a missing one
  means Arabic, and an Arabic `profile.json` or backup does not have it.
- Start message: `"handwritings": {"ar":"<id>","en":"<id>","ur":"<id>"}` instead of `"handwriting"`, which still means the one for Arabic. The page
  sends both once a handwriting for another language is chosen. Each word is drawn in the handwriting of its own language.
- English has its own way in `murmurink/handwriting/english/`; samples, joining, variation, ruled lines and page cleaning are shared. Latin
  samples are kept mirrored, so the shared code sees writing from right to left. docs/research/english-handwriting.md has the results.

- Urdu goes the Arabic way (`learn_hand(…, language="ur")`) with its own reader (`urdu_reader.py`), letters (`letters.py`) and built letters
  (`urdu.py`). docs/research/urdu-handwriting.md has the results.
- On the page a line is Urdu if it was spoken in Urdu or if more than one word in eight has a letter that only Urdu has (`isUrdu` in `paper.js`). A
  typed line without such letters is taken for Arabic, until one comes; then the whole line is drawn again.
- A page that cannot be read gives `unreadable_page`, one that does not fit its text `text_mismatch`. The page names the chosen language in both.

## Accounts (L1)
- `murmurink/accounts/` knows people, passwords, sessions and links; its docstring is the interface. `--accounts` switches it on. Without
  it nothing asks for a login, and there is one place for all data, on the old folder.
- `murmurink/server/places.py`: a `Place` holds everything of one person: handwritings, own words, ink, learning. A handler marked
  `@personal` gets the place of the session's account and must use nothing else. **A new route that shows personal data must be
  `@personal`**; `tests/test_two_accounts.py` fails for a route that it does not know.
- `murmurink/server/turns.py`: how many may speak, learn or upload at once on the whole server. Raise the numbers there. Codes that end in
  `_other` mean that somebody else is using it.
- Data: `data/accounts.db` and `data/accounts/<id>/` with `handwritings/` and `words.json`.
- The page knows its account from `<meta name="khatt-account">`, sends its id as `X-Khatt-Account` (`?account=` for the WebSocket), and
  gets 409 `account_changed` if somebody else has logged in since. This only protects against mix-ups; the cookie alone decides.
- `web/storage.js` adds the account's id to every key, except the language. Logging out removes them; a login that ends by itself does not.
- Ink has `Vary: Cookie`, so that the next login in the same browser does not get it from the cache. All else under `/api/` is `no-store`.
- `python -m murmurink.accounts … adopt NAME` copies the data from before the accounts into one.

## The look of the page
- `web/look.js` holds the choices of the "Paper" menu and keeps them in `localStorage` (`khatt-page`): a paper with the distance
  between its lines in millimetres, a number for the size of the writing, and the colours. It writes them on `#sheet`: colours and paper
  as data attributes, the two numbers as `--lines` and `--number`. `style.css` makes `--pitch` (distance between two lines) and `--size`
  (of the writing) of them. Writing of size 18 just fits lines of 8 mm; the millimetres only give the proportions.
- The lines are never nearer than `--room` allows, so that no writing runs into the line above: writing that is too big makes them wider.
- What was stored before the papers (`size` as a word, `spacing`) is turned into numbers in `look.js`, with the lines it had then.
- Ink pictures come from the server as they were written. A colour is one SVG filter (`index.html`) over all words together, so no
  picture is drawn or loaded again. One filter for each picture made new words late on a page full of small writing. What lies
  behind a word is therefore see-through there. A dark background always uses light ink.
- `paper.toPicture()` reads the same CSS values. The colours of the filters are the same as `--one-ink`: change both together.
- `web/styles.js` holds the "Handwriting" menu: learned handwritings and ready-made styles. Each language remembers its
  own style (`khatt-styles`). A style is a web font in `web/fonts/`, loaded only when a word is shown in it. The word stands there at
  once in the normal font.
- No font can move a line. The font "Murmurink Line" has only a space and comes first in every font list, so it alone decides the height
  of a line and the place of its baseline. `size-adjust` in `style.css` makes the styles look equally big.
- `web/speech-options.js` has the spoken language (menu at the speak button) and the switches for harakat and corrections, which stand in the menu
  "Settings" with the language of the page's own texts (`app.js`, `strings.js`).
- Nastaliq needs higher lines (`data-tall`). This changes when a language or style is chosen, never when a word arrives.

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
Python side: `murmurink/harakat/` with `load() -> Vowels` and `Vowels.add(words: list[str]) -> list[str]`: same length, and removing the
harakat gives the input back exactly. `installed() -> bool`; without the model the option is hidden, not broken.

**Languages.** `GET /api/abilities -> {"languages":["ar",…],"harakat":bool}` says what is installed. Words the handwriting cannot
write have `ink: null` and are shown in a ready-made style. A language without a learned handwriting gets no ink at all, and the page shows a line
of Urdu as a whole in one handwriting or style, because a mix looks untidy. Harakat are for Arabic only.

**Two directions in one line.** A line runs in the direction of its first letter. Arabic words and words in ink are boxes, in which
the browser sees no letters, so in a line of the other direction the page puts invisible direction marks around them
(`putInReadingOrder` in `paper.js`). The marks exist only on the page, never in the text that is copied or saved.

**Another language while speaking.** The page stops the recording and starts a new one, because the start message names the language.
The microphone runs on: `Dictation.takeOver()` keeps what is said from that moment, and sends it once the old recording has got its
last words. So there is only one recording at a time, and the words stay in order.

**Editing while speaking.** Settled words belong to the page: the user may change, remove or add any of them, also during a
dictation. Words that are not settled are locked. Server word ids keep counting recognised words, whatever the user edits, so
the page keeps its own link between an id and what now stands on the page.

| Ticket | Owner of |
|---|---|
| E1 | `web/`, `tests/browser/` |
| S1 | `murmurink/speech/`, `murmurink/server/`, `deploy/`, `tests/*.py`, `tests/speech/` |
| H2 | `murmurink/harakat/`, `murmurink/handwriting/`, `tests/harakat/`, `tests/handwriting/` |

## Noticing another language (M3)
The language of the start message is the starting guess. `murmurink/speech/noticing.py` checks it at the start of each phrase and goes over to
another installed language when that is clearly better; the docstring there says how, docs/tickets/M3.md how well.
- Start message: `"notice": bool` (false, so that old pages keep working). `GET /api/abilities` gains `"notice"`: whether the server can.
- With `notice`, `text` messages have `"language"`, the one in use now, and each word its own `"language"`. A message may come only because
  the language has changed. Words of a phrase whose language is not certain are not settled, so they may still be replaced as a whole.
- Python: `SpeechEngine.notices()`, and `open(language, expected, others)` with `others`: what is expected in each other language.
  `Transcript` has `languages` (one for each word, settled and newest) and `language`; both are empty in an ordinary recording.
- Harakat are for Arabic words only, and ink is for words of a language with a learned handwriting. Fixes are looked for in each run of words of one language by itself.
- Page: `web/turns.js` starts a line where the direction changes, also after a change by hand. It goes by the language of the words, not by
  their letters. `SpeechOptions.follow()` shows the language in use; the user's choice is kept, and the next recording starts with it.

## Fixes: known phrases, own words and slips (contract for tickets S2, W2, F2, E2; the orchestrator owns this section)
The recogniser's words stay as they are: settled words still never change in `text` messages. Improvements come as separate messages,
like harakat, so that they never delay a word and the user can always go back.
- Types: `Heard` and `Fix` in `murmurink/fixes/__init__.py`. Each finder is a plain function without side effects:
  `murmurink/fixes/phrases.py`: `find(words: list[Heard], language: str, own_words: list[OwnWord]) -> list[Fix]` (W2), with `OwnWord(text, heard)`;
  `murmurink/fixes/slips.py`: `find(words: list[Heard], language: str) -> list[Fix]` (F2). They get the settled words of the recording,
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

## Everything in one file, and a slow device (O3)
- `GET /api/everything` gives all handwritings and the own words of a person as one ZIP: `meta.json` (`khatt-everything`), `words.json`, and for each
  handwriting a folder with the three files of a single backup. The page without a server writes and opens both kinds (`web/engine/store/backup.js`).
- `{"type":"slow","is_slow":bool}`: only without a server. The device is more than 5 s behind, or has caught up. At 30 s comes `please_stop`.

| Ticket | Owner of |
|---|---|
| S2 | `murmurink/server/`, `murmurink/speech/`, `murmurink/harakat/`, `tests/*.py`, `tests/speech/`, `tests/harakat/`: harakat after a pause and faster; messages, own words |
| W2 | `murmurink/fixes/phrases.py` and its data, `tests/fixes/test_phrases.py` |
| F2 | `murmurink/fixes/slips.py` and its data, `tests/fixes/test_slips.py` |
| E2 | `web/`, `tests/browser/` |
| M2 | research only, scratch folder and `docs/research/mixed-languages.md` |
