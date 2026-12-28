# Faster learning of a handwriting (ticket P1)

**Reachable now, with today's reader and today's likeness: three pages in about 28 s instead of 79 s on the laptop, with
a peak of 424 MB instead of 789 MB. The target (10 to 20 s, 100 to 300 MB) is only met by a small reader of our own.**
No ready-made reader is both faster and as accurate.

**Setting A is built now (ticket P2). The final numbers for quality, time and memory are in `docs/tickets/P2.md`;** the ones
below are the prototype's. Built, it takes the same time and peaks at 432 / 457 / 547 MB for 1 / 3 / 5 pages.

- **Laptop:** Ryzen 7 PRO 4750U, 4 threads, load 2 to 4 (the slower "today" runs: 5 to 6). **"2 cores"** is the laptop held to two logical processors with
  2 threads, as an *estimate* of the server. The real server is slower: it took 350 s for five large pages, where the
  2-core run took 186 s (other pictures). Expect up to twice the 2-core times there.
- Pages: 12-megapixel photos of a ruled notebook with vowel marks, no text given. Memory is the whole process.

## Result

| | 1 page | 3 pages | 5 pages |
|---|---|---|---|
| Laptop, today | 38 to 42 s, 642 MB | 79 to 97 s, 789 MB | 129 to 165 s, 1,332 MB |
| **Laptop, prototype A (recommended)** | **19 to 21 s, 424 MB** | **28 s, 424 MB** | **38 to 39 s, 478 MB** |
| Laptop, prototype B (small weights) | 16 to 17 s, 329 MB | 24 s, 332 MB | 33 to 34 s, 377 MB |
| 2 cores, today | 61 s | 114 s | 186 s |
| **2 cores, prototype A** | **34 to 36 s** | **48 to 49 s** | **65 to 66 s** |
| 2 cores, prototype B | 27 to 28 s | 39 to 40 s | 53 s |

A and B are the same code. A uses the full weights and today's picture width. B uses 8-bit weights and lines stretched
1.2 times instead of 1.5. Two runs each; "today" on 2 cores is one quiet run. After learning, the process keeps 200 to
290 MB (today 540 to 740 MB). Learning in a separate process, the app itself went from 64 to 119 MB. The built version, in one
process, settles at 142 to 196 MB.

## Quality: A is within about 0.3 points of today, close to the noise; B loses about 1 in 100 letters more

Judged by the original code and reader. Seeds change the random practice words, so their spread is the noise.

| Seven modern test writers (one line-splitting failure left out, see below) | Today | A | B |
|---|---|---|---|
| Letters misread on the page | 9.3% | 9.3% | 9.1% |
| Letters lost in drawn words, per seed | 4.9 / 4.9 / 5.2% | 5.4 / 5.2% | 6.2 / 6.2 / 5.9% |
| Likeness distance (lower is closer) | .240 / .241 / .234 | .253 / .239 | .243 / .230 / .236 |
| Letters taken from the font | 11.8 / 11.4 / 11.5% | 12.1 / 12.1% | 12.1 / 11.9 / 12.0% |
| Letter errors of an independent reader (Nuqta) | 3.3 / 3.1 / 4.4 / 4.6% | 2.6 / 4.6% | 4.6 / 6.1 / 5.1 / 3.4% |

- Ten KHATT writers, B only: lost 5.1% today, 4.8 / 5.3% with B. Likeness .140 against .147 / .148. A was judged
  on KHATT writers and on the user's hand later: see P2. User's own hand, B: lost 7.3% today, 7.8% with B, one run each.
- Pictures side by side (four writers, the user's hand; an early build of B): same style, single words better in either.

**The likeness gap (.192 to .240) comes from one case, `modern_4`.** It went from .37 to 1.15, and its letters from the
font from 45% to 87%. Over the other 17 writers likeness is .181 today and .187 / .182 with B, font letters 8.1% and 8.4%.
- The loss is real and plain in the picture: B learns that page sideways, so its hand is mostly printed font with rubbish
  strokes. Today's hand has the writer's style, with stray letters. For `modern_1` both look alike.
- The cause is a **bug in today's code**. `guess_line_count` says 2 lines for a clean page of 5, so only 1, 2 and 3 are
  tried. All read badly, and then the page is tried sideways. Today "3 lines, upright" wins narrowly (doubt .193 against
  .199) and 62% of the letters are still misread. In the prototype "sideways" wins (.187 against .205).
- **No speed setting avoids it.** Full weights and full width fail there too (87% misread). The fix is to also try twice
  the guessed count when a page reads unclearly. That costs time only on such pages. **Built and tested in P2:** 11% of the letters are misread now.

## Where the time and memory go today (three pages, laptop, one 79 s run)
| Work | Seconds | | Memory of the process | MB |
|---|---|---|---|---|
| Reader network on the pages (144 lines) | 19.6 | | Python, numpy, OpenCV, web server | 66 |
| Splitting the page into lines | 15.4 | | + three decoded photos | 131 |
| Erasing ruled lines | 15.0 | | + torch | 295 |
| Reader in `practise` (80 lines) | 9.0 | | Peak while reading pages | 789 |
| Reader in `repair_words` | 4.9 | | Kept afterwards | 590 |
| Rest: page image work 7, letters 6 | about 13 | | | |

**The 1.3 GB peak with five pages has one cause:** a strip 24 pixels high and 2,052 wide is taken for a line and enlarged
to over 12,000 pixels. That single read takes the process from 627 to 1,207 MB. Padding flat strips prevents it.

## What each change brought
| Change | Effect | Kept |
|---|---|---|
| Page image work rewritten (paper at quarter size, rules and seams in one pass) | 16 to 23 s of processor time per page to under 2 s; same ink on test pages, 96 to 97% overlap on four user pages | yes |
| ONNX Runtime instead of torch (MIT licence, new dependency) | reader process 404 to 223 MB; short line 76 to 48 ms, same output within 0.0001 | yes |
| 8-bit weights | peak of the reader 218 to 136 MB, 81 to 24 MB on disk; time gain small here | only B |
| Lines stretched 1.2 instead of 1.5 | about 40% less processor time per line; same errors on whole lines (24.8 against 25.0%) | only B |
| Photos opened one by one, finished lines packed, memory handed back | part of the drop to 424 / 332 MB; not measured alone | yes |
| Scores reused, unchanged lines not read twice | 144 to 64 page reads | yes |
| 40 practice lines instead of 80, or none | 40: saves about 4 s, lost letters 5.2 to 5.8%; none: 10.4% (7 writers) | no |
| Reading only half of the lines to choose the line count | one writer from 8 to 33% misread | no |
| Batching lines; splitting long lines; stretch 1.0 | no gain; errors 9.5 to 12%; errors 9.5 to 13% (KHATT) | no |

## Ready-made readers: none replaces the present one

Letter errors on 120 lines of SAQR / 39 lines of KHATT, measured here. Times were taken at differing loads.

| Reader | Licence stated by its authors | Errors | Processor time per line |
|---|---|---|---|
| Present: arabic-htr-small, 20.3M weights | **none, which blocks selling** | 25.0 / 9.5% | 0.9 s |
| [FixFips/arabicocr-khatt](https://huggingface.co/FixFips/arabicocr-khatt), 15M (2026-07) | MIT, but trained on KHATT | 23.6 / 7.4% (KHATT flattered) | 4.3 s |
| [Kraken small](https://zenodo.org/records/21788405), 3.2M (2026-08) | Apache-2.0 | 32.6 / 23.9% | 2.0 s |
| [Tarjama mobile](https://huggingface.co/ahmedsamirtarjama/arabic-ocr-cpu-mobile), 8 MB (2026-10) | Apache-2.0 | 35.8 / 30.2% | 0.4 s |
| [Kraken tiny](https://zenodo.org/records/21788403), 0.7M (2026-08) | Apache-2.0 | 38.9 / 31.7% | 0.6 s |
| [sdkv2/muharaf](https://huggingface.co/sdkv2/muharaf-arabic-ocr), 4.3M | MIT, trained on non-commercial data | 46.5 / 34.5% | 2.5 s |

A licence on weights does not settle the rights to the training data. Not tested: PyLaia Arabic, arabic-ocr-nano, Kraken medium.

## A small reader of our own (about 2M weights)
- **Speed, measured with an untrained network of that size:** 14 ms for a normal line on 4 threads, 30 ms on 2 cores.
- **Training time here, estimated:** 1.03 s per 16 lines measured, so 18 hours per million lines shown, and probably one
  to three million: **18 to 54 hours**. A rented graphics card would be much faster (not priced).
- **Data that may be used commercially:** SAQR (CC BY 4.0, 2,263 modern lines; now our test set, so it must be split by
  writer) and lines the app draws itself from SAQR hands and open fonts, with exact letter positions. Not usable:
  Muharaf and AraMS (non-commercial), KHATT (research terms, not checked by me).
- **Do not train it on the present reader's output:** it would inherit the licence doubt.
- **Accuracy is the open question.** Published: a reader trained on KHATT has 26% letter errors with 100 lines, 13% with
  1,000 and 8.8% with 4,500 ([arXiv 2605.02089](https://arxiv.org/html/2605.02089)). We have few real lines, so drawn lines must close the gap.

## Plan (3 pages; work is a guess)

| Stage | Laptop / 2 cores | Peak | Quality risk | Work |
|---|---|---|---|---|
| 0. Fix the line guess, pad flat strips (**done**) | as today | five pages: below 1.3 GB | improves it | hours |
| 1. Prototype A (**done**) | 28 / 48 to 49 s (measured) | 424 MB | low; KHATT writers and tests still to run | 2 to 3 days |
| 2. Learn in a separate process (not done) | same | app keeps about 120 MB | none expected | 1 day |
| 3. Own small reader | about 15 / 17 s (estimate) | about 250 MB (estimate) | high until trained | 1 to 3 weeks |

B is the fallback if the server's memory matters more than one lost letter in a hundred.

**The target is met if** a 2M reader comes close to the present one on modern handwriting and gives letter positions as
exact. Then three pages take about 15 s on the laptop, and possibly 30 s on the real server. Five pages stay near 20 s on the laptop.
The next step would be one training run of about 20 hours, stopped if errors on unseen SAQR writers stay above 30%.

Prototype and measurements: `/tmp/claude-1000/s/659293091723/scratchpad/p1` (`fast2/`, `out/`). A restart can delete that folder.
