# P2-reuse: do not compute the same sound twice

Status: built and tested in a copy, **not applied**. Files in `~/.cache/khatt-scratch/p2reuse/`: `tinyasr.patch` (replaces the project's)
and `browser.patch` (D1's of 09:35, with the lines that must change). No new dependency or setting, no change in Python or JavaScript.

**Result: the same text, bit for bit, with 20 to 21% less work in today's setup and 15 to 16% less with D1's new rhythm.**
D1's rare re-reading saves more; this comes on top. Reusing the deeper layers is not possible exactly, and not worth it approximately (below).

## Where the time of one reading goes
Native, one thread, Arabic: 98 readings of 4.75 s on average (2 FLEURS dev clips, 26 s), load 15 to 18. Processor time, rounded.

| Part | Share | What it needs to hear |
|---|---|---|
| Features | 2% | 25 ms |
| First convolutions with ConvNeXt | 22% | 0.23 s: from 68 ms before a row's start to 158 ms after it |
| Encoder: feed-forward | 35% | its own moment, but its input comes from the two parts below |
| Encoder: convolutions | 16% | the past and a stretch of the **future** |
| Encoder: attention and what uses it | 18% | the **whole window**, past and future |
| Search | 6% | everything before |

The six encoder stacks take 9 to 13% of the total each. Position codes take 0.2%, and buffers are already reused within a reading.

## What was built: exact reuse
- **The front end (the first two rows of the table) reads each sound once.** `FrontRows` in `model.rs` keeps its output by place in the recording, for the stream,
  all re-readings, D1's peeks and the end-of-turn check (English pack only). Computed again: rows at a window's start, beside a cut pause, and
  those that heard the silence after the newest sound.
- **Never fewer than nine rows at a time:** the kernels round differently for eight or fewer. Without this the first version was not identical.
- **The stream no longer reads a second of silence at the end** of a recording; its words were thrown away. D1's newest patch does the same.
- Windows need no fixed steps: cuts already fall on whole rows. Memory: at most 1.2 MB, for 30 s.

## Gain
Counted in processor instructions, which hardly depend on the load (`count.py`), without loading the model. Development clips.

| Billions of instructions per second of speech, old -> new | Today's setup, a reading every 0.28 s | A reading every 3 s | D1's rhythm (stream 0.32 s, peek 0.16 s, reading 1.5 s) |
|---|---|---|---|
| FLEURS Arabic (5 clips, 66 s) | 4.03 -> 3.19 (-21%) | 1.11 -> 0.91 (-18%) | 2.29 -> 1.94 (-16%) |
| FLEURS English (5 clips, 47 s) | 3.57 -> 2.85 (-20%) | 1.27 -> 1.04 (-18%) | 2.41 -> 2.03 (-16%) |
| FLEURS Urdu (5 clips, 57 s) | 4.03 -> 3.21 (-20%) | 1.16 -> 0.96 (-17%) | 2.51 -> 2.12 (-16%) |
| Common Voice Arabic (10 clips, 48 s) | 2.59 -> 2.07 (-20%) | 1.12 -> 0.91 (-19%) | 2.21 -> 1.87 (-15%) |
| Common Voice English (10 clips, 48 s) | 3.32 -> 2.66 (-20%) | 1.33 -> 1.07 (-19%) | 2.66 -> 2.25 (-16%) |
| Arabic without pauses (1 recording, 86 s) | 4.74 -> 3.74 (-21%) | not counted | 2.50 -> 2.10 (-16%) |

- Processor time agrees but is less exact. Clips in turns, load 7 to 8, D1's rhythm: 13 to 20% less in six sets. Today's setup: 16 to 23% less in four sets, 4% in one
  recording (English without pauses). Time after "stop" on one thread, D1's rhythm: Urdu 508 -> 401 ms, Common Voice Arabic 370 -> 305, English 121 -> 83.
- Browser program (relaxed SIMD, one thread, in Node, D1's rhythm), processor time per second of speech: Arabic 0.71 -> 0.58 s, Urdu 0.89 -> 0.74, English 0.79 -> 0.69.

## Accuracy: identical
- **0 of 134 comparisons differ** with the final code: native, today's setup 51 clips (477 s), native, D1's rhythm 57 clips (706 s), browser program 26 clips (192 s). The
  clips are partly the same in the three groups; all three languages, FLEURS and Common Voice dev (Common Voice has no Urdu here), and recordings without pauses.
- All events were compared, live and final: words, times and end-of-turn values. So word errors cannot differ. For scale: 11.2% word
  errors on 449 clips (6,175 words) have a 95% range of 9.9 to 12.5%, found by drawing the clips again.
- The engine's clock stood still for this, so that old and new read at the same moments. In real life the faster one reads a little more often.
- New unit tests: rows keep their place; nothing is shared across a cut; made-up sound with cuts and peeks gives the same encoder output with and without
  sharing. The last one needs a pack (`KHATT_PACK=.../ar.tzf cargo test --release`); it fails if the reach is set too short, which I tried.
- Rust: all 35 tests pass with the final code (both patches, English pack); with the Arabic pack they last passed one version earlier. `tests/speech` (37) ran in a copy with an **earlier version**, before the stream's front end and the end-of-turn
  check shared rows too: all passed at load 12. A later run at load 25 failed twice (the full-processor test and "most words are right" in English). The second then passed
  twice in turns with the old library; the first was not repeated. **With the final code `tests/speech` and `tests/engine` have not run**: run them when applying.

## Why not the deeper layers
- **Exactly: impossible.** A reading looks at its whole window in every layer, in both directions, so each new sound changes every row. Only the
  stream has layers that look back, and it already keeps their results.
- **Approximately: not built and not measured by overlap.** The stream already is such an approximation. Whole clips, 449 of the five dev sets, 3,168 s, 6,175 words:

| | Word errors | Processor time per second of speech |
|---|---|---|
| Stream, steps of 0.64 s | 14.0% | 0.063 s |
| Stream, steps of 0.32 s | 14.8% | 0.072 s |
| One full reading (beam 4) | 11.2% | 0.079 s |

  The gap of 3.6 points (95% range 2.5 to 4.7) is **clearly more than chance**: the stream cannot replace the reading. Stream with 0.32 s / full: FLEURS Arabic
  9.4 / 6.9, English 13.3 / 10.2, Urdu 14.2 / 12.9; Common Voice Arabic 9.1 / 5.1, English (Indian accents) 25.4 / 17.7. D1's small sample had looked better.
  One reading is cheap; old deep rows could only save part of the second and later ones, at the risk of the same loss.

## Readings that can be left out
- The engine already skips a re-reading if neither speech nor a new word of the stream came since the last one (seen in the code, not counted).
- **Idea, not built:** read again only where the stream was unsure. Reading the less sure half costs 0.55 points more errors (0.23 to 0.88) with 0.32 s steps, 70% costs
  0.26 (0.05 to 0.48); the limits were chosen on the same clips. It saves less than 0.04 s per second of speech, so I would leave it.

## Risks
- Both patches must be applied together. If D1 changes `browser.patch` again: copy it to `d1_browser.patch`, then `merge.sh`, `merge_fix.py`, `finish_merge.sh`.
- Another model with other first convolutions needs other numbers; the unit test notices it. Zapformer models are read as before.

## Not tested
A phone, ARM processors, a real browser, several threads in the browser, delays by the clock, a quiet laptop, the whole app. `models/browser/` was not rebuilt.

## To apply it
Both patches at once: the old `browser.patch` does not apply on the new `tinyasr.patch`. From the project folder, with `P=~/.cache/khatt-scratch/p2reuse`:
1. Check that nothing moved: `md5sum murmurink/speech/tinyasr.patch browser/browser.patch` must give `e16239b2...` and `18347c81...`. If only the second differs, D1 changed it:
   `cp browser/browser.patch $P/d1_browser.patch; bash $P/merge.sh; cd $P; python3 merge_fix.py; bash finish_merge.sh` makes a new `$P/browser.patch`; it stops with an error if it needs a person.
2. `cp $P/tinyasr.patch murmurink/speech/tinyasr.patch; cp $P/browser.patch browser/browser.patch`
3. `uv run python -m murmurink.speech.setup` (needs network, git and cargo; also before shipping, because `ship.sh` sends the library).
4. With the variables of `browser/README.md`: `uv run python browser/build.py`.
5. `uv run python -m pytest tests/speech tests/engine`, on a quiet laptop.
To go back: restore both patches, then steps 3 and 4.

**Not built:** the `browser.patch` handed over differs from the tested one only by D1's change of 09:35 (stream and peek on one thread). Both patches apply and the merge had
no new conflict, but this exact version was not compiled. The tested pair is `browser.tested.patch` with `d1_browser.tested.patch`.
