# Learning an English handwriting (ticket E1)

**Yes, it works, with one small new model and mostly the code that Murmurink has.** Reader: PP-OCRv6 small (Apache 2.0),
cut down to English letters: **6.1 MB**. It says where each letter is; the page is then cut and drawn as for Arabic.
Without being told the text, the prototype learned nine writers from three scanned pages each. New sentences drawn from
them were nearer to the right writer than to the eight others **in 9 of 9**. By eye, separate writing looks like the
person's own. Joined writing has the style, but, by my eye, about one word in five to ten has a visible fault.
**Not tested: real phone photos of real handwriting, a phone, the browser.** No generator can be used on a phone.

**Update, 30 December: built into the app in Python** (`murmurink/handwriting/english/`), with the 6.1 MB reader. The numbers of section 2 are those
of the first trial with the full reader; those of the app are in docs/tickets/E1-english.md.

Pictures: `out/overview_test_read_1.png` and `_2.png` (page left, new text right), `out/photo_Cedarville-Cursive.png`.

## 1. What exists
"Measured here" is marked; all other numbers are the authors'. Pages opened on 29 December 2026.

### Readers
| Model | Gives places | Size | Licence: code and weights / training data | Date | Published accuracy | Runs as |
|---|---|---|---|---|---|---|
| **[PP-OCRv6 small](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx)** | yes (CTC) | 21 MB; 6.1 MB cut down (made here) | Apache 2.0 / not published | Jun 2026 | 61% of handwritten English lines without any error, own test | ONNX; made for phones |
| [PP-OCRv6 medium](https://huggingface.co/PaddlePaddle/PP-OCRv6_medium_rec_onnx) | yes | 77 MB | same | Jun 2026 | 68%, same test | ONNX |
| [PP-OCRv6 tiny](https://huggingface.co/PaddlePaddle/PP-OCRv6_tiny_rec_onnx) | yes | 4.5 MB | same | Jun 2026 | 39%, same test | ONNX |
| [PP-OCRv5 English](https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx) | yes | 7.8 MB | same | Aug 2025 | 85% of lines, mostly print | ONNX |
| [DE-HTR v2](https://huggingface.co/naeyn/de-htr-web-v2) (German) | yes | 10 MB | Apache 2.0 / **all named and free**: CC BY 4.0, AFL 3.0 | Aug 2026 | 8.0% letter errors, German | ONNX, browser |
| [PyLaia IAM](https://huggingface.co/Teklia/pylaia-iam) | yes | 43 MB | MIT / **IAM** | 2023-24 | 8.4% on IAM | pickle only: not tried |
| [Xournal++ SimpleHTR](https://huggingface.co/PellelNitram/xournalpp-htr-simple-htr) | roughly, 32 steps a word | 13 MB | MIT / **IAM** | 2026 | 5.6% on words, writers not kept apart | ONNX |
| [gigapdf handwriting](https://huggingface.co/ronylicha/gigapdf-ocr-handwriting) | yes | 13 MB | **non-commercial** / IAM and others | Jun 2026 | none for this version | ONNX |
| [TrOCR small](https://huggingface.co/microsoft/trocr-small-handwritten) | **no, text only** | 64 MB in 8 bits | MIT for the code, none stated on this model's page / **IAM** | 2021-24 | - | ONNX copy; slow, one letter group at a time |

Smaller hobby models trained on IAM (Sachin-0001, Shad0wKillar 11.5%, IsmatS 13%) are pickle files and not better.

**IAM and selling.** Its [terms](https://fki.tic.heia-fr.ch/databases/iam-handwriting-database) allow "non-commercial research purpose only". A
label "MIT" on a model trained with it covers the author's work, not that promise. Whether weights are bound by it is not
settled in law; one [model page](https://huggingface.co/MHamdan/HAND-models) says plainly that no commercial rights can be given. So: nothing trained on IAM for a product.
**PP-OCR** gives its weights under Apache 2.0, which allows selling, but does not list its training data. That is a small open
risk. The answer to it, if ever needed: train a reader on the free data below, as DE-HTR did (3 hours on one graphics card, by its author).

### Generators that imitate a style
| Model | Licence / data | Why not |
|---|---|---|
| [Emuru](https://huggingface.co/blowing-up-groundhogs/emuru), [Eruku](https://huggingface.co/blowing-up-groundhogs/eruku) | MIT, Apache 2.0 / made pages | 719 million weights (counted in the project's file), 2.9 GB |
| [One-DM](https://github.com/dailenson/One-DM), [DiffusionPen](https://github.com/koninik/DiffusionPen) | MIT / **IAM** | One-DM needs 50 rounds of a large network for each word |
| [VATr](https://github.com/aimagelab/VATr), [HWT](https://github.com/ankanbhunia/Handwriting-Transformers) | MIT; VATr++ states none / **IAM** | single words in a style like the person's, not their letters |

None can draw a word on a phone within 50 ms; I did not time them. "Prepare once" does not help either: letters made one by one still have to be joined,
which is the part that a generator would solve, and it would invent shapes instead of using the person's ink.

### Tools and data
- Font makers: [draw-your-font](https://github.com/danilo-znamerovszkij/draw-your-font) (MIT) and [handwrite](https://github.com/yashlamba/handwrite) (MIT) want
  separate letters or a printed form. One shape per letter; nothing for joined writing. Murmurink's own cutting is already further.
- Word finder [WordDetector](https://github.com/githubharald/WordDetector) (MIT), line finder PP-OCRv6 tiny det (1.8 MB, Apache 2.0): not needed, Murmurink's line finder works.
- **Free to use, also in a product, with the source named:** [CSAFE](https://doi.org/10.25380/iastate.10062203.v2) (CC BY 4.0; 475 writers, 27 scanned pages each, known text;
  used here), [GNHK](https://github.com/GoodNotes/GNHK-dataset) (CC BY 4.0; camera photos), [ScaDS German](https://doi.org/10.5281/zenodo.18301532) (CC BY 4.0).
  NIST SD 19 (single hand-printed letters): terms not clear to me, not used.
- **Not for a product:** IAM, CVL and IMGUR5K (non-commercial).

## 2. The trial
Photo -> Murmurink's cleaning and lines -> slant taken out -> reader (lines stretched 1.6 times) -> words corrected with a list of
107,000 -> cut along the path with the least ink -> samples of single letters **and of every run of letters up to whole
words** -> odd samples dropped -> trial words read back -> drawing. A Latin word in a mirror runs like an Arabic one,
so Murmurink's joining, spacing and variation are used unchanged on mirrored samples.

**Not finished:** the same test of cuts with DE-HTR, and the lines of all test pages by hand. The code runs on scans that lie the right way up only.

**Which reader** (measured here; only 2 pages of one joined hand, no word list, so rough): letters misread by medium 23.5%, small 23.8%, v5 English 28.8%, tiny 32.6%, DE-HTR 45.8%.

### Real scans: CSAFE, three pages a writer, 300 dpi, drawn text never written by them
| Nine writers, median | Text not given | Text given |
|---|---|---|
| Likeness distance to the writer's *other* pages | 0.087 | 0.071 |
| The same to the other writers | 0.495 | 0.490 |
| The writer's own pages among each other | 0.023 | 0.023 |
| Right writer comes first | 9 of 9 | 9 of 9 |
| New text misread, longest pieces / single letters only | 5.3 / 3.7% | 5.8 / 4.2% |
| Own page misread by the same reader | 16.6% | 16.6% |

**Letters named without the text** (8 of these writers, 16 pages): 81% of the letters were used, **5.4% of those got a wrong name**. That is
too high rather than too low, because a word that the writer changed counts as wrong. The range is wide: 0.3 to 3.2% on tidy
separate hands, 3 to 7% on joined ones, up to 16% on hasty ones, 28 and 45% on w0345. Later checks drop some of the wrong ones.


- "Misread": letters read wrongly by a second reader (PP-OCRv5 English) that has no part in learning. The figure for own pages is too high,
  because some writers left words out.
- Likeness is Murmurink's measure (`evaluation/likeness.py`), smaller is nearer. It ranks writers; it is not a percentage.
- Pages used for the likeness were not learned from, but have the same words as those that were.
- Three of the nine (w0032, w0080, w0087) had been seen while building. The six unseen alone, text not given: distance 0.096, first in 6 of 6, misread 6.5%.
- Weak case: w0345 writes small letters as capitals. 7 small letters missing, 25% misread; with the text given 53%, probably because capitals then stand for small letters.

### Made pages, where the place of every letter is known (free fonts, exact lines without photo effects)
Right = right name and at least 70% shared ink with the true letter.
| | Letters used | Right | Wrong name | Badly cut |
|---|---|---|---|---|
| Separate, 6 fonts, text given | 99% | 99.4% | 0.0% | 0.6% |
| Separate, text not given | 71% | 99.2% | 0.1% | 0.7% |
| Joined, 4 fonts, text given | 92% | 92.6% | 0.3% | 7.0% |
| Joined, text not given | 65% | 89.8% | 0.9% | 9.3% |

Joined differs by font: 73% (Homemade Apple) to 99% (Dancing Script) without the text. Fonts are more regular than people.
Made 12-megapixel photos with light, blur, tilt and noise, text not given: Caveat 99% of the letters used, 0.2% wrong names; the same on ruled
paper 99%, 0.0%; Cedarville Cursive (joined) 92%, 2.3%.

### Time and memory (laptop, 2 threads, other work running)
- One made 12-megapixel photo, text not given: **21 s, 346 MB** at most (34 s of processor time). Reader cut down to 6.1 MB: 24 s, 294 MB.
- Three scans: 42 to 88 s of processor time, median 55.
- Drawing a word: median 1.4 ms, 95% 2.4 ms, without making the PNG. Limit: 50 ms.
- Phone: not measured.

### Joined writing
- Cutting single letters out works, but a shared stroke has no true border. Typical faults: an extra stroke (`bruead`, `abrout`), a lost one (`dinnr`), a stub after the last letter.
- **Keeping runs of letters and whole words is right, and is built.** "the", "and", "ing" then come out as the person wrote them. More pages help here most.
- It is no cure: for this text the second reader misread a little more with long runs than with single letters (5.3 against 3.7%).
  To the eye, long runs look more natural in joined hands. The choice should follow how much a person joins.

### Letters that are missing
From three pages 0 to 7 small letters were missing (usually j, q, x, z), and more capitals and digits. Today they come from the base font in the person's pen
width, size and slant, and a careful eye sees them. Better, in this order:
1. **Give a text to copy** with every letter, capital and digit at least twice, about 8 lines. This also makes names certain. Pages of free text stay possible.
2. After learning, show which letters are missing and offer one line to write.
3. Build from relatives: a capital like its small letter (c, o, s, v, w, x, z), as Arabic borrows bodies.

## 3. Plan
1. **Reader:** PP-OCRv6 small, only the 74 letters and signs of English, 16-bit weights: 6.1 MB (3.0 million weights). It read 16 of 16 lines like the full one; single uncertain steps differ (by up to 0.78 in share), so repeat the tests with it.
2. **Python** (about a week, a guess): move `code/` into `murmurink/handwriting/latin/` (letters, words, cutting, hand), a profile with its script (`"script": "latin"`),
   checks for sideways pages, cancel, progress, `PageProblem`s, tests. Page cleaning and drawing stay shared.
3. **Browser and Android (Rust):** both come from `browser/learning/`. `network.rs` holds one fixed network, so the new one must be written: 57 convolutions, a small attention part, no LSTM.
   Then ports of word list, cutting and choosing. The drawing in JavaScript (`web/engine/ink/`) needs the mirror and slant only. This is the larger half of the work.
4. **Size to add:** 6.1 MB reader, about 0.3 to 0.4 MB word list (estimated, compressed). The Arabic reader is 41 MB.
5. **Before release:** real phone photos from several people, and the user's judgement.

**Risks:** joined hands (quality), hands written in capitals, faint pencil on photos, wrong line counts on short pages; PP-OCR's unnamed training data.
**Licences to list:** PP-OCRv6 Apache 2.0 (keep its notice); word list from hunspell-en-US/SCOWL (package says LGPL 2.1 or later and BSD-like: use SCOWL's own free list instead); CSAFE CC BY 4.0, tests only.
The base font Playpen Sans Arabic also has the Latin letters (OFL).

**Honest judgement of the likeness.** Separate or half-joined writing: good enough that I would show it. Fully joined writing: recognisable at a glance,
not yet clean: a reader stumbles over some words. English is easier than Arabic for separate hands and about as hard for joined ones.
