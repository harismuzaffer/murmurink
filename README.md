# Murmurink

Speak Arabic and watch it being written, while you speak, in your own handwriting.
Everything runs on your computer. Nothing is sent to the internet.

## Start

```
cd /home/tux/code/me/khatt
uv run python -m khatt
```

Open http://127.0.0.1:8765 in Firefox, allow the microphone, press **Start speaking**, and talk.
Lighter words may still change. Press Ctrl+C in the terminal to stop Murmurink.

## Add your handwriting

1. Take a photo of any Arabic, English or Urdu page you have written: dark pen, plain paper, flat, in even light, filling the picture.
   JPG, PNG or WebP; iPhone HEIC is not supported. Two pages give a closer result than one; five is the most.
2. Open **Handwriting** at the top (on a phone in **More**), click **Add my handwriting**, choose the photo, and press **Learn my handwriting**. It takes about half a minute for three photos, once.
3. Check the preview, name it and save it. It is then in use.

Murmurink reads the page itself. If the preview has wrong letters, choose **Something else** under *This page says* and type
what the page says. No written page yet? The same window has a text to copy that contains
every form of every letter. For English or Urdu choose the language in that window first; each has its own text to copy.

## Good to know

- Your text stays in Firefox on this computer, unencrypted, until you press **Clear**.
- Handwritings are stored in `data/handwritings/`. **Manage my handwritings** in the menu **Handwriting** changes them. Your photos are not kept: once learning has
  ended only the learned ink is left. Handwritings from older versions still have their photos in their folder, `page_1.png` and so on.
- **Handwriting** at the top also has ready-made styles for each language. Murmurink learns Arabic, English and Urdu
  handwriting, each from pages in that language. Each language remembers its own style or handwriting.
- **Paper** at the top changes the kind of paper, the writing size, the paper colour and the ink. The browser remembers it, and
  **Save picture** looks the same. It is locked while you speak, so that the words stay where they are.
- A saved handwriting does not change. For a better one, add a new handwriting from more or better photos, then delete the old one.
- Click a word to correct it, or click anywhere and type. This also works while you speak; only the lighter words are locked.
  Ctrl+Z takes back any change.
- **Line**, **Paragraph** and **Title** at the top work while you speak and afterwards. The small bar shows where the
  next word will go.
- The language beside **Start speaking** is the one you speak (Arabic, English or Urdu). You can change it while you speak; nothing
  you say is lost. Arabic is written with harakat, which **Settings** at
  the top can switch off. About 1 word in 6 gets
  a wrong mark, mostly on its ending, so read them through.
- **To go on in another language while you speak**, switch on "Follow my language" in **Settings**, and pause for half a second
  before you change. Murmurink notices after about two seconds, writes the
  phrase again in that language, and starts a new line where the writing direction changes. One undo takes that line back.
- Speak close to the microphone in a quiet room: other voices nearby can add false words.
- Standard Arabic works best. Dialects are clearly weaker.

## Set up on a new computer

Needs Linux, [uv](https://docs.astral.sh/uv/), git and Rust's `cargo`. Internet is needed for this step only.

```
uv sync
uv run python -m khatt.speech.setup
uv run python -m khatt.handwriting.download
uv run python -m khatt.harakat.setup     # optional: harakat
```

This was only run on the computer Murmurink was built on. A fresh install is not tested.

## On the server

`deploy/ship.sh` uploads this folder to the server and restarts Murmurink there. `deploy/murmurink.caddy` is the Caddy part.
The site has no password. The data on the server is kept in `~/khatt/data`, and the site does not show it.

The server only hands out files (`--on-device` in `deploy/compose.yml`): each browser downloads the models once, does all the work
and keeps the handwritings itself. "Save everything" and "Open a backup" carry them to another browser. See `docs/tickets/O3.md`.

Murmurink can also ask everybody to log in with an account of their own (`--accounts`). This is built but switched off, and not released:
`docs/tickets/L1.md` says how to use it and what is left to do. Without `--on-device` and without accounts, a password in Caddy must protect the server.

## If something goes wrong

| What you see | What to do |
|---|---|
| Murmurink says the speech model is missing | Run the setup commands above |
| The page cannot reach Murmurink | Check that it is still running in the terminal, then reload; your text is kept |
| Murmurink could not read this page | Use a sharper, brighter photo of an Arabic page, or type what it says |
| Text appears late | Close heavy programs; speech needs about 2 of 16 processor threads |

## Before giving Murmurink to anyone else

- TinyASR, the speech engine, is GPL-3.0: you must offer the app's source under the same licence.
- The handwriting reader model states no licence. Get permission or replace it first.
- The harakat model is MIT, but part of its training text was for non-commercial use only. `docs/tickets/H2.md` names an alternative.

## For developers

| Folder or file | What it holds |
|---|---|
| `khatt/speech/` | Live recognition |
| `khatt/handwriting/` | Learning a hand and drawing words |
| `khatt/harakat/` | Adding harakat to Arabic words |
| `khatt/server/`, `web/` | Server and page |
| `khatt/accounts/` | Login, invitations and limits, for a server that several people use |
| `tests/` | Tests: `uv run pytest`, or without the slow part `uv run pytest --ignore tests/browser` |
| `evaluation/`, `testdata/` | Final exams and their data. Some of it is non-commercial: do not ship it |
| `experiments/` | Research code; the app does not use it |
| `docs/ARCHITECTURE.md` | How the parts connect |
| `docs/BOARD.md` | Tickets, decisions and what is left |
| `docs/DEPENDENCIES.md` | Every dependency, its reason and licence |
| `docs/TESTING.md` | Test data and pass limits |
