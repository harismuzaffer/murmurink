# Testing Khatt

How the finished app is judged: the test set, the four measures, their measured accuracy, and pass/fail limits.
Numbers here were measured on 27 December 2026 unless marked "not tested".

## Test set

Sources and licences: `testdata/LICENCES.md`. One row per item in `testdata/speech/manifest.jsonl` and
`testdata/handwriting/manifest.jsonl`. **Models and settings must not be trained or tuned on these items.**

**Speech:** 89 WAV files, 16 kHz mono.

| Group | Clips | Content |
|---|---|---|
| FLEURS | 18 | read Modern Standard Arabic, 4 to 26 s, all female |
| Common Voice | 22 | 11 male and 11 female, all different speakers, 3 to 8 s |
| SADA | 17 | Saudi TV: 6 Najdi, 5 Hijazi, 5 Khaliji, 1 Egyptian; 10 male, 7 female |
| Derived | 32 | 8 clips each with babble noise at 15 dB, at 5 dB, and at -40 dBFS level; 4 with 6 s pauses; one of 3 min 36 s; silence; white and brown noise |

**Handwriting:** 15 writers, 49 pages, 16 bad inputs.

| Group | Writers | Content |
|---|---|---|
| `modern_1` to `modern_8` | 8 | ballpoint on white paper, one paragraph each: 5 lines to learn from, 2 held out |
| `archive_1` to `archive_7` | 7 | full pages, 19th and 20th century, 2 to 3 pages to learn from, 1 to 2 held out |
| `bad/` | | rotated 7 and 90 degrees, shadow, low resolution, ruled paper, blank, photo, printed text, truncated, corrupt, empty |

`split` is `source` (the app may learn from it), `heldout` (judging only) or `bad` (see its `expected` field).

## Measures

Run from `evaluation/`. Tests: `uv run pytest`.

### Word and character error rate: `text_metrics.py`
`uv run python text_metrics.py results.jsonl`, rows with `reference` and `hypothesis`.
Normalisation rules are at the top of the file. "Strict" ignores tashkeel, tatweel and punctuation.
"Lenient" also treats أ إ آ as ا, ى as ي and ة as ه. Limits below use lenient. Agrees with the `jiwer` library.
Numbers written as words and as digits count as different.

### Latency: `latency.py`
`uv run python latency.py events.jsonl`, rows with `id`, `event`, `time_ms`. Event names are at the top of the file.
Reports median, 95th percentile, maximum, and results that never arrived.

### Likeness: `likeness.py`
`uv run python likeness.py --manifest ../testdata/handwriting/manifest.jsonl --writer modern_1 out1.png out2.png`

Compares outline angles (contour hinge) with the held-out pages of all 15 writers. Lower distance is closer.
Give it about two full lines or more.

It **does separate real writers**. From `calibrate_likeness.py`:

| Check on real pages | Writers | AUC | Pair accuracy | True writer ranked first |
|---|---|---|---|---|
| SAQR, first lines against last two lines | 199 | 0.972 | 92.8% | 45.7% |
| Test set, held-out against source pages | 15 | 0.987 | 97.6% | 86.7% (modern 6 of 8, archive 7 of 7) |
| Same, held-out pages blurred | 15 | 0.948 | 92.1% | 80.0% |
| Same, held-out pages at half size | 15 | 0.931 | 90.5% | 80.0% |
| Same, held-out ink thickened | 15 | 0.957 | 93.6% | 86.7% |

AUC is the chance that a same-writer pair is closer than a different-writer pair (0.5 is guessing).
Pair accuracy is balanced and uses the best threshold for that same data, so it is slightly optimistic.
Median distance: same writer 0.18, different writers 0.40 (SAQR). Printed text scores 0.44 against its nearest writer.

Limits:
- It says whose writing this is nearest to, not whether a person would be fooled. Look at the output as well.
- Modern pairs come from one page, so pen and scanner are the same on both sides. Accuracy across separate
  modern pages is **not tested**. The archive writers do use separate pages, but one document each.
- `modern_1`/`modern_2` and `modern_3`/`modern_6` write alike and are sometimes swapped. Rank 2 is normal there.
- Added ruled lines confuse it on modern pages. Judge output on plain paper.
- It has not been tried on generated writing: **not tested**.

### Legibility: `legibility.py`
`uv run python legibility.py lines.jsonl`, rows with `image` and `reference`. One text line per picture, 1600 px wide.
The reader is Nuqta-Arabic-OCR 0.8B on llama.cpp, 4 threads, 7 to 9 s per line on the busy laptop.

| Condition (lenient) | Lines | Character errors | Word errors |
|---|---|---|---|
| Real handwriting | **10 of 56** | 6.8% | 25.3% |
| Printed text | 16 | 0.1% | 0.6% |
| Handwriting, slightly warped | 16 | 11.7% | 30.2% |
| Handwriting without dots | 16 | 28.4% | 70.4% |
| Handwriting scrambled | 16 | 78.6% | 130.2% |

It **does react to bad writing**, in the right order. But the real-handwriting baseline is provisional: the run was
stopped early to free the CPU, and covers only `modern_1` (7 lines) and `modern_2` (3). To finish it (about 8 minutes):
`uv run python calibrate_legibility.py real`. Archive writers: not tested.
The reader is a language model and can guess likely words, so read a sample yourself too.

## Pass/fail limits

| Area | Pass | Basis |
|---|---|---|
| First partial text | 95th percentile under 500 ms, none missing | project goal |
| Final text | 95th percentile under 700 ms, none missing | project goal |
| Handwriting render | 95th percentile under 50 ms | project goal |
| Word errors, FLEURS and Common Voice | at most 15%, each | judgement; no speech baseline measured here |
| Noise 15 dB, noise 5 dB, quiet | at most 5, 20 and 3 points worse than the same clean clips | judgement |
| Dialect (SADA) | report only | no baseline |
| Silence and noise | 0 words output | a hallucination is always wrong |
| 6 s pauses, long clip | at most 3 points worse than the same clean clips; no lost sentence | judgement |
| Likeness, 8 modern writers | rank 1 for at least 6, rank 1 or 2 for all, median distance at most 0.24 | real pages: 7 of 8 rank first in this direction, all within 2, median 0.16; 0.243 is the SAQR threshold |
| Likeness, 7 archive writers | rank 1 for at least 6 | real pages: 7 of 7 |
| Legibility, the 56 modern lines | character errors at most 5 points above real handwriting: 12% now | provisional baseline; warped writing scores 11.7%, writing without dots 28.4% |
| Bad inputs | the `expected` result for all 16, no crash | manifest |

Set the speech limits again once ticket R1 has a clean baseline, and the legibility limit after the full run.

## Rebuilding

Downloads are in `testdata/_downloads/`, one directory per source, and can be deleted once testing is finished.

1. FLEURS `test.tsv` and `audio/test.tar.gz` from `data/ar_eg` into `_downloads/fleurs/`.
2. [SAQR_Dataset.zip](https://zenodo.org/records/21800019) unpacked into `_downloads/saqr/x/`.
3. `astronaut.png` from the scikit-image package into `_downloads/photo/`.
4. `uv run python fetch_muharaf.py`, `build_speech.py`, `build_handwriting.py` (seeded: same items every time).
5. For legibility: llama.cpp release `b13733` (`ubuntu-x64`) into `_downloads/llama_cpp/bin/`, and the Q4_K_M and
   mmproj files of [Nuqta-Arabic-OCR-0.8B-GGUF](https://huggingface.co/SalahALHaismawi/Nuqta-Arabic-OCR-0.8B-GGUF)
   into `_downloads/recogniser_nuqta/`.
