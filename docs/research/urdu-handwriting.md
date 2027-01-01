# Learning an Urdu handwriting (ticket U1)

Trials of 29 December 2026 on the laptop. "Measured" means measured here; every other number names its source.

## Answer

**Yes, and it is much nearer than expected. The present method (cut the person's own ink, join it again) works for Urdu once it knows
the Urdu letters and gets a reader for Urdu.** No generative model and no whole-ligature method is needed for ordinary handwriting.

1. **First step, no new model: Urdu from an Arabic page.** Readable and clearly the same hand in all three hands tried. It looks like Naskh,
   which is not how most people write Urdu.
2. **Second step, the real goal: learn from the person's Urdu page.** With a free ready-made reader for printed Urdu (ONNX, 36 MB) the
   method learned from 8 lines each of 3 writers. The hand is recognisable at a glance.
   After the second round about 10 to 14 words of 100 are misread by an independent reader, against 23 to 26 before (see below).
   Real phone photos are still not tested.
3. **Steep, book-like Nastaliq does not work yet.** Letters inside a group come out wrong, though the groups themselves are found.

Before shipping: find out what the reader was trained on (its page does not say), and try real phone photos. None were used here.

## Second round: the faults, and 12 new writers

The numbers and faults in the sections below this one are from the first round. This section is the present state.

| Change | Where |
|---|---|
| Language of the page is a parameter; ی and ک stay apart only for Urdu, Arabic is untouched | `learn(..., language)`, `letters.py` |
| The tail of a joined ے runs back under its word. It is now found first and given to ے, not to the letters above it | `tail_below` in `cutting.py` |
| A letter much higher than it can be (the ی of لی that kept the ل) is not used alone, only together with its neighbour | `doubt_cuts` in `urdu.py` |
| Loose arms of ک and گ go to the nearest ک or گ; one without an arm is not learned; a ک before ا or ل is learned only with that letter | `attach_arms`, `doubt_cuts` |
| The font steps in sooner (cost 2 instead of 3), and samples are tested in twice as many practice lines | `samples.py`, `urdu.py` |
| Without a text, a letter read with less than 90% certainty is not learned | `doubt_names` |
| More line counts are tried, so the two pages with a missing line now give 8 of 8 | `find_layout` |

**Measure.** Ten new lines (100 words) written with each hand are read by `loay/pg-ocr-urdu-large-v1`, which took no part in learning. A word
is wrong if one of its letters is misread; spaces are not judged. It is by the same author as the reader used for learning, so the
two may share habits. The settings were chosen on writers 2-7, 9, 15 and 22; the 12 test writers (16, 18, 19, 23, 24, 27, 28, 30, 32, 146, 148, 152)
were used only for this one run, except that some of their lines were in the reader comparison of the first round.

| Words wrong of 100, mean of 12 writers | Before | Now |
|---|---|---|
| Page with its text | 26.1 | **14.3** |
| Page with photo effects, text not given | 22.8 | **10.5** |
| *For comparison:* the writers' own pages, same reader | 31.3 | |
| *For comparison:* our lines in the base font alone | 3.0 | |

- The last row is what the judge misreads in tidy writing, so roughly 7 to 11 words of 100 are the fault of our hands.
- Every one of the 12 writers improved without a text; with a text 11 did, and writer 30 went from 12 to 13.
- Counting wrong spaces too: 30.8 to 19.8 with the text, 27.1 to 16.6 without.
- Part of the gain is more font: own ink fell from 75-90% to 68-89% without a text.
- The Arabic reader was tried as a second judge and is **useless for this**: it misreads 49 of 100 words even in the base font.
- Why a page without its text does better was not studied. The 90% rule applies only there; the same rule with a text (50% and 80%) did not help.

By eye (`out/final_photo_1.png`, `out/final_photo_2.png`, `out/final_given_*.png`): all 12 can be read and look like their writer. Left: small
strokes under the line of writer 24 are learned as part of letters; د of writer 32 is flat; م and ع before ج or ی ("معجون", "معیشت") are crowded in
several hands; the final ی sometimes keeps an extra tooth.

## Pictures (in `out/`)

| Picture | Shows |
|---|---|
| `sheet_arabic.png` | Trial a: three Arabic pages above, Urdu written with each hand below |
| `c_plain_4.png`, `c_plain_9.png`, `c_plain_15.png` | Trial c: a real Urdu page above, new sentences in that hand below |
| `sheet_urdu.png` | Two Urdu pages with photo effects **and no text given**, and a page in a steep Nastaliq font |
| `places_view.png` | Cutting into joined groups: strokes in the order of writing, and below what the cutting made of them |
| `look_uhwr.png`, `look_ouhd.png` | How people really write: samples of both data sets |

## What people really write

In both data sets below (about 1,000 and 311 writers, in Pakistan) the everyday hand is **between the two**: letter shapes of
Nastaliq (long flat ے, short teeth, a bowl for ی), but nearly level on the line, with little of the slope of a printed book. This is
my reading of about 30 lines, not a count. It decides the matter, because a level line is what the present method needs.
- "Everyday Urdu handwriting resembles Nastaliq calligraphy, but with some differences"; Naskh is the second style
  ([Zer o Zabar, Northwestern University](https://openbooks.library.northwestern.edu/zerozabar/front-matter/introduction/)).
- That children start with Naskh is said only in a [forum post](https://groups.google.com/g/persian-typography/c/ayPZiw32YGc). I found no official source.

## Trial a: Urdu from an Arabic page

Pages: `modern_1`, `modern_4`, `modern_7` of the project's test data (SAQR, CC BY 4.0), 5 lines each.

| Letter | Made from |
|---|---|
| پ چ ژ | own ب ج ر with the three dots of ش or ث |
| ٹ ڈ ڑ | own ب د ر with the person's ط, made small and drawn with the full pen |
| ں, ی | own ن without its dot; own ي with dots only inside a word |
| ک گ | own ك with a shortened ب bowl at the end; for گ the end of the arm is copied above it |
| ھ, ہ | own ه from the start of a word; a tooth with a small hook below (the hook is drawn, not the person's) |
| ے | **font**, redrawn in the person's size and pen. Arabic has no such stroke |

- Measured: 79 to 86% of the letters of six test sentences are the person's ink or built from it, the rest is the font. 25 to 33 s for each page.
- By eye: everything can be read. Weak: the initial ٹ looks like ڈ in two of three hands; three dots of some hands are a small blob;
  a very flat final ی (`modern_7`) looks like ر; ے and ں look tidier than the rest.
- Honest judgement: "my hand, writing Urdu like an Arab". Good for people who write Naskh, a stopgap for all others.
- The Arabic reader does not know ٹ ڈ ڑ ژ ھ, so these built letters are not checked by reading them back.
- **A saved handwriting must be learned again**: it keeps finished letters, not the bare bodies that these are built from.

## Trial b: readers

Measured on 60 lines of each set, letters and digits only, 2 threads, on a busy laptop. "Shape" counts ٹ as ت, ی as ي and so on.

| Reader | NUST-UHWR test: errors / shape | OUHD-L: errors / shape | Time for a line |
|---|---|---|---|
| `arabic-htr-small`, in the app today | 46.6% / 31.8% | 45.3% / 27.5% | 1.0 to 2.1 s |
| `loay/pg-ocr-urdu-v1`, made for **printed** Urdu | 26.9% / 25.5% | 26.9% / 25.3% | 0.2 to 0.4 s |
| the same, with a fifth of the height added as empty paper above and below | 23.2% / 22.0% | 22.3% / 21.3% (other lines) | 0.1 to 0.2 s |

- The empty paper was chosen on 40 OUHD-L lines (25.5% to 15.0% there); the last row uses other lines, so it is the fair number.
  The times are not comparable with each other: the load of the laptop changed between the runs.
- Good enough to **find** letters of a known text, too weak to show its reading to the user as finished text.
- **It gives places** (CTC, one step per 4 columns, as the present reader). With known text, 87.1% of 689 joined groups got the right
  strokes, 6.5% wrong ones, 6.4% none. The truth comes from the pen paths of OUHD-L. It covers 40 of 338 lines, those whose strokes
  could be counted without doubt, so probably tidier ones. Places of single letters inside a group were not measured.
- A first version of this check said 65%. That was a mistake of the check, not of the cutting, and is replaced.

### Readers found

| Model | Text | Size | Licence | Accuracy (source) | Files | Verdict |
|---|---|---|---|---|---|---|
| [loay/pg-ocr-urdu-v1](https://huggingface.co/loay/pg-ocr-urdu-v1), Dec 2026 | printed, Nastaliq and Naskh | about 18 M, 36 MB (16 bit), 23 MB (8 bit) | Apache 2.0; **training data not named** | 1.9% on printed pages (its page) | ONNX | **Tried. Best usable** |
| [loay/pg-ocr-urdu-large-v1](https://huggingface.co/loay/pg-ocr-urdu-large-v1), Dec 2026 | printed | about 47 M, 93 or 54 MB | as above | 1.7% printed (its page) | ONNX | Not tried |
| [PKoCR Nano](https://github.com/basimzafar/pkocr-nano), Dec 2026 | printed **and handwritten** | 8.5 M, 34 MB (17 MB in 16 bit) | code MIT; **weights excluded from it**, trained partly on non-commercial data | 8.7% UHWR, 12.5% PUCIT-OHUL without its 617 MB language helper (its page) | pickle | Not run (rule: no pickle). Best fit technically, but the licence blocks it |
| [Harf v3](https://huggingface.co/OmgItsAmmer/urdu-nastaliq-ocr-qwen3vl-2b-GGUF), Nov 2026 | both | 2 B, 1.1 + 0.8 GB | Apache 2.0, training data named and open | 9.2% on 200 lines of unseen OUHD-L writers (its page) | GGUF, LoRA | Too big for a phone, gives no places |
| [UTRNet](https://github.com/abdur75648/UTRNet-High-Resolution-Urdu-Text-Recognition), 2023 | printed | 47 M for the large one (via qalam-urdu-ocr) | CC BY-NC-SA 4.0, research only | 93% on printed lines (its paper, quoted by Harf) | pickle | Licence blocks it |
| [NUST conv-transformer](https://github.com/dll-ncai/urdu_printed_and_handwritten_text_recognition) and [online version](https://github.com/dll-ncai/Online-Urdu-HWR) | both | not stated | none stated | 5.3% UHWR ([IJDAR 2022](https://link.springer.com/article/10.1007/s10032-022-00416-5), from a search result) | weights not published | Ask the authors |
| [ET-Network](https://pmc.ncbi.nlm.nih.gov/articles/PMC11101039/), 2024 | handwritten | not stated | none stated | 5.3% UHWR (paper) | not published | - |
| [axcelerateai](https://github.com/axcelerateai/urdu-handwriting-recognition-using-deep-learning), 2022 | handwritten | not checked | MIT; data licence not stated | not checked | TensorFlow 1 | Outdated |
| [umaimafawad711-code](https://github.com/umaimafawad711-code/urdu-handwriting-recognizer), Nov 2026 | handwritten words | 4.9 MB | MIT; trained on UNHD and PUCIT-OHUL | 7.2% (its page, unclear on which lines) | TFLite | Not run (format rule); data licences unclear |
| [cxfajar197/urdu-ocr](https://huggingface.co/cxfajar197/urdu-ocr), 2024 | said to be handwriting | 1.2 GB | behind a login | none | safetensors | Needs an account |
| [Waraq](https://huggingface.co/Hami23/waraq-urdu-ocr), Dec 2026 | printed; handwriting "not tested" | 2 B, 4.3 GB | Apache 2.0 | - | safetensors | Too big |
| `rakansuliman/arabic-htr-v2` | Arabic manuscripts | 698 M | Apache 2.0 | 12.3% Arabic (its page) | safetensors, pickle | Too big. `arabic-htr-small` still states **no licence** |

Many "si26" models on Hugging Face are course work without a stated accuracy.
**None is at once good at handwriting, small, free for any use, and safe to open.**

### Data for training our own reader

| Data | Content | Licence |
|---|---|---|
| [NUST-UHWR](https://zenodo.org/records/21674269) ([copy](https://huggingface.co/datasets/dronefreak/NUST-UHWR-Urdu-Handwriting)) | 10,605 lines, about 1,000 writers, 159 MB | **CC BY 4.0**; must not be used to identify writers |
| [OUHD-L](https://zenodo.org/records/20642162) | 2,403 lines, 311 numbered writers, with pen paths | **CC BY 4.0**, with consent of the writers |
| [Urdu Handwritten Text Dataset](https://data.mendeley.com/datasets/bg2sctsysf/1) | one passage copied by many people; size not stated | CC BY 4.0; not opened |
| PUCIT-OHUL | 7,401 lines, 100 writers | non-commercial (according to PKoCR Nano): do not use |
| UNHD, UKHD, CLE | - | unclear; "academic use on request" until published; paid |

Fonts, all SIL OFL 1.1: [Nastaliq Khodkar](https://github.com/AlirezaParsi/NastaliqKhodkar) (ballpoint look, all Urdu letters), Noto Nastaliq
Urdu, Gulzar; for Naskh **Playpen Sans Arabic, which the app has already and which contains every Urdu letter**.

Earlier work: cutting Nastaliq into ligatures is described mostly for print (for example 97.1% of 2,347 ligatures
[recognised](https://www.researchgate.net/publication/262352012_Recognition_of_Nastalique_Urdu_ligatures), from a search result). For writing in a
person's style I found one Urdu paper (Memon, Ul-Hasan, Shafait, [ICDAR 2023](https://doi.org/10.1007/978-3-031-41685-9_27), paywalled, a GAN)
and no published weights.

## Trial c: Urdu pages, joined groups, Nastaliq

**Coverage** (measured on the 10,605 transcripts of NUST-UHWR; 15 lines for a page; mean of 40 random draws; tested on 1,000 other lines).
A group averages 1.96 letters, and 38% of the groups are single letters.

| Pages | Different groups | All groups covered | Groups of 2 and more letters | With dots placed apart | Whole words | Single letter forms |
|---|---|---|---|---|---|---|
| 1 | 148 | 65.2% | 47.8% | 74.4% | 46.8% | 96.0% |
| 2 | 241 | 73.1% | 58.7% | 81.0% | 56.6% | 98.4% |
| 5 | 443 | 81.4% | 70.8% | 87.5% | 68.2% | 99.5% |

So **whole groups alone are not enough, even from five pages**: a third of the words would lack a part. The present method takes a whole
group where the page has it and single letters elsewhere, which is the right mix. (The page is random lines, so real pages on one subject may cover less.)

**Learning from Urdu pages.** 8 lines of one writer, put together as a page (OUHD-L, CC BY 4.0). The lines were written on paper over a pen tablet, so
the ink is cleaner than a photo.

| Page | Text given | Lines found | Groups matched with ink | Own ink in the test text | Time |
|---|---|---|---|---|---|
| writers 4 / 9 / 15 | yes | 8 / 8 / 8 of 8 | 149 of 151, 135 of 135, 150 of 154 | 82 / 84 / 83% | 21, 23, 275 s (busy laptop) |
| 4 / 9 with our photo effects | yes | **7** / 8 | **122 of 151**, 135 of 135 | 84 / 81% | 24, 25 s |
| 4 / 9 with our photo effects | no | 8 / 8 | 145 of 151, 131 of 135 | 85 / 81% | 27, 25 s |
| text of writer 4 in the steep font | yes | **7** of 8 | **117 of 151** | 81% | 18 s |

"Matched" says that ink was found for a group, not that it is the right ink. No likeness score was computed: the project's measure was made for Arabic.

What goes wrong, by eye:
- **Final ی after a joint** loses its head and reads as ں, or gets a tooth too many (اپنی, گی, لکھائی). The commonest fault, and ی is everywhere.
- **Without the text**, misread letters come back in the writing: میری became "پیری" with writer 9.
- م in the middle, and ہ inside a word, are sometimes cut badly. ٹ ڈ ڑ and ھ often come from the font and look rounder than the rest.
- The line count is one short on two of the eight pages.
- **Steep font**: letters stand above each other, so upright cuts take parts of the neighbour: ہے became "ہیں". This needs another way of cutting.

## Plan

| Step | What | Effort (guess) | Result |
|---|---|---|---|
| 1 | Urdu letters in the letter tables, `urdu.py`, ink for Urdu words | small | Arabic learners can write Urdu, Naskh look |
| 2 | Choice of language when learning; the Urdu reader; better final ی; tests with 10 or more writers and real photos | medium | Urdu pages of everyday hands |
| 3 | Our own small reader, trained only on the two CC BY sets | medium, needs a GPU or a long night on mains | clean licence, probably better places, maybe under 10 MB |
| 4 | Cutting along the stroke instead of upright, height of each letter inside a group | large, uncertain | steep Nastaliq |

I recommend 1 now, with the hint "best for Naskh"; then 2, behind a "trial" label; 3 before the app is given to others.
Ask for the language of the page, as planned for the other languages: the two readers do not judge each other's pages.

### Changes
`out/urdu.patch` holds the change to `murmurink/handwriting/` used here (a trial, no tests written).
- **Python**: `letters.py` (letters, families, marks), `cutting.py` (marks, loose arm of ک and گ), new `urdu.py`, `learning.py`, a second reader class
  (`scripts/pg_reader.py`, 45 lines). `clean()` may no longer turn ی and ک into ي and ك, which touches Arabic: **the Arabic tests must be run; I did not.**
  In the steps for practising, letters and common words must be those of the page's language.
- **Page and server**: `web/styles.js` offers learned handwritings only for Arabic; `docs/ARCHITECTURE.md` says that ink is for Arabic words only. Both must change.
- **Browser engine and Android (one Rust source, `browser/learning/src/`)**: the same tables in `letters.rs`, `cutting.rs`, `learning.rs`.
  Step 1 needs only this. Step 2 also needs the new network in `network.rs`: it is a Conformer, so it has convolutions along the line and sigmoid
  gates that the present code lacks. Or train step 3 in the shape of the present network, and no new code is needed.
- **Size**: step 1 nothing. Step 2 adds 36 MB (16 bit) to the Android app and to the download in the browser; 23 MB with 8 bits (not tried).
- **Phone speed was not measured.** On the laptop the Urdu reader was no slower than the present one.

### Licences to settle
1. `pg-ocr-urdu-v1` says Apache 2.0 but not what it was trained on. Fine for trials; ask its author before giving it to others.
2. `arabic-htr-small`, needed for step 1 as today, still states no licence.
3. The CC BY sets ask for a credit in the app, also for a model trained on them (safest reading; not legal advice).

## Not done
- **No reader was trained.** The laptop had about an hour of battery left, and other agents needed the processor.
- No real phone photo of an Urdu page, no page of one person longer than 8 lines, nobody who reads Urdu daily has judged the pictures.
- Rust, browser and phone: only read, nothing built. Harakat and Urdu digits were not looked at.

## How to repeat
In the folder of this ticket: `scripts/patch_app.py` changes the copy in `app/`; `readers.py 60 0`, `prepare_lines.py`, `places.py 40 pg`, `coverage.py`,
`arabic_to_urdu.py modern_1`, `urdu_page.py plain 4 9 15`. Outputs are in `out/*.txt`. `fetch_ouhd.py` fetched the first 480 MB of OUHD-L.
