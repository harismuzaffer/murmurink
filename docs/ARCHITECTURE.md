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
