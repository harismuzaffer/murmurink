# Licences: what must be in order before others get the app

Read on 29 December 2026. Not legal advice; I am no lawyer.
**[F]** = stated by the source linked. **[R]** = my reading. **[L]** = a question for a lawyer.

## Answer

1. **The GPL problem has just gone away, if we update.** TinyASR changed from GPL-3.0 to **Apache 2.0** today, 29 December 2026, 12:33 UTC
   ([commit ded454f](https://github.com/dkaraush/tinyasr/commit/ded454fb883c967cbb970a866170ada4b7f85fc9)). Between our pinned commit and today only
   `Cargo.toml`, `LICENSE` and `README.md` differ, so code and models stay the same. Our own code need not be opened, and a paid version is allowed.
   Until we move the pin, our copy still carries the GPL text.
2. **The Arabic handwriting reader must not be given out.** It has no licence, and a letter from its author would not be enough: it was trained on data that
   forbids commercial use (Muharaf, AraMs-28k), data for research only (KHATT) and data with unknown terms (Makhzan).
3. **No ready-made Arabic replacement is clean.** Every small one whose training data I could check used Muharaf or KHATT. The clean way is a small reader of our own.
4. **Harakat (Ichkil) is fine for a free app by its own licence, doubtful for a paid one:** part of its training text is CC BY-NC.
5. **The planned readers have clear licences (Apache 2.0) but unnamed training data.** Bigger problem with the Urdu one: its author says it is not for handwriting.
6. **The app and the page show no notices today.** The list to show is at the end.

**So a public version is possible soon, without learning an Arabic handwriting** (the ready-made styles stay), and with the notices.

**Careful:** `/learning-files/` (the unlicensed reader) is protected only by the site's password. If the password goes, everybody can download it.
Take `models/browser-learning/` out of the upload first (`deploy/ship.sh`, line 17). The Android build packs the reader too
(`learning-reader.bin`, `android/engine/build.py`), so today's app file must not be passed on.

## What a visitor or app user gets

W = website, A = Android app.

| Item | Where | Origin | Licence | Duties | State |
|---|---|---|---|---|---|
| Our page, app, drawing, corrections, learning program | W A | ours | ours to choose | none | choose one |
| TinyASR engine, changed by our patches | W A | github.com/dkaraush/tinyasr, pinned at `39021c5` | pinned copy: GPL-3.0-or-later. From `ded454f`: Apache 2.0 | licence text, keep notices, say that we changed files | **move the pin** |
| Speech packs ar, en-es-it-pt, hi-mr-ur; `tinylid` (`tinylid` in A only) | W A | same repository, `models/` | same | same | **move the pin** |
| Silero VAD | W A | github.com/snakers4/silero-vad, via TinyASR | MIT | copyright line and licence text | add notice |
| Harakat model Ichkil 0.3.0, as 16-bit weights | W A | huggingface.co/ichkil/ichkil | MIT | licence text and author | add notice; paid: see below |
| **Arabic handwriting reader `arabic-htr-small`**, as 16-bit weights | W A | huggingface.co/rakansuliman/arabic-htr-small | **none** | no permission to pass on found | **take out** |
| Letter shapes `letters.bin`, `learning-font` | W A | made from Playpen Sans Arabic | SIL OFL 1.1 | licence text beside it | **text is missing** in `web/` |
| Fonts Amiri, Aref Ruqaa, Noto Nastaliq Urdu, Caveat, Mynerve (cut down) | W A | see `docs/DEPENDENCIES.md` | SIL OFL 1.1 | copyright and licence with each copy; do not sell alone | files are there |
| Font Homemade Apple (cut down) | W A | github.com/googlefonts/homemadeapple | Apache 2.0 | licence text, say it was changed | text is there; add the change |
| Word list in `fixes.bin` | W A | counted from Tatoeba, Wikipedia, AG News | CC BY 2.0 FR; CC BY-SA 4.0; AG News: non-commercial | name the sources | **rebuild without AG News** |
| List of phrases, list of 245 Arabic words | W A | ours, as far as the notes show | ours | none | fine |
| Two sound samples | W | FLEURS (Google) | CC BY 4.0 | credit, link, changes | credited on the test page |
| Sample page of handwriting | W | SAQR | CC BY 4.0 | the same | credited on the test page |
| AndroidX libraries, Kotlin library | A | Google, JetBrains | Apache 2.0 | licence text | add notice |
| serde_json, serde_core, itoa, memchr, zmij | A | crates.io | MIT, or MIT by choice | copyright and text | add notice |
| Rust standard library, compiled into every engine | W A | rust-lang.org | MIT or Apache 2.0 | licence text | add notice; missing in our list |

Not given out: the Python packages, OpenCV, ONNX Runtime and torch (server and setup), and the test data in `testdata/`.

### The deciding sentences [F]

- **TinyASR now:** "tinyasr, including the model files in `models/`, is licensed under the Apache License 2.0"
  ([README](https://github.com/dkaraush/tinyasr#license)). The [model page](https://huggingface.co/TelegramMessenger/TinyASR) says the same.
- **TinyASR training:** "Models were trained primarily on YODAS v3 ... a corpus of Creative Commons-licensed YouTube audio" (same README).
- **Apache 2.0, section 4:** "You must give any other recipients of the Work or Derivative Works a copy of this License" and "You must cause any modified files
  to carry prominent notices stating that You changed the files" ([text](https://www.apache.org/licenses/LICENSE-2.0.txt)). TinyASR has no NOTICE file.
- **Silero:** "The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software"
  ([licence](https://raw.githubusercontent.com/snakers4/silero-vad/master/LICENSE)).
- **Ichkil:** "Released under the **MIT** license." Training: "built from Sadeed-Tashkeela, Tashkeela / Fadel train, Shamela ..." ([card](https://huggingface.co/ichkil/ichkil)).
  Sadeed Tashkeela is marked `cc-by-nc-4.0` ([page](https://huggingface.co/datasets/Misraj/Sadeed_Tashkeela)).
- **OFL:** copies may be "bundled, redistributed and/or sold with any software, provided that each copy contains the above copyright notice and this license"
  ([text](https://openfontlicense.org/open-font-license-official-text/)). For apps: "At a minimum you must include the copyright statement, the license notice and the
  license text" ([FAQ](https://openfontlicense.org/ofl-faq/)). GitHub lists OFL-1.1 for all five fonts and for Playpen Sans, Apache-2.0 for Homemade Apple.
  Only Aref Ruqaa reserves a name ("EURM10"), which we do not use.
- **Tatoeba:** "the default Creative Commons Attribution 2.0 France license (CC-BY 2.0 FR)" ([terms](https://tatoeba.org/en/terms_of_use)).
- **Wikipedia:** give credit by "a hyperlink (where possible) or URL to the page or pages you are re-using"
  ([rules](https://en.wikipedia.org/wiki/Wikipedia:Reusing_Wikipedia_content)).
- **AG News:** for research "and any other non-commercial activity" ([card](https://huggingface.co/datasets/fancyzhx/ag_news)).
- **FLEURS:** `cc-by-4.0` ([card](https://huggingface.co/datasets/google/fleurs)). **SAQR:** "Creative Commons Attribution 4.0 International", read in the
  [DOI register](https://api.datacite.org/dois/10.5281/zenodo.21800019), because Zenodo refused my automated requests.
- **AndroidX:** "The Apache Software License, Version 2.0" in the published package files of activity, core and webkit. **Kotlin:** Apache 2.0
  ([licence folder](https://github.com/JetBrains/kotlin/tree/master/license)). **Rust:** "dual-licensed under Apache 2.0 and MIT terms"
  ([COPYRIGHT](https://github.com/rust-lang/rust/blob/HEAD/COPYRIGHT)). The five crates: crates.io.

A plain list of single words is probably not protected text [R]. Naming the sources costs nothing, and dropping AG News removes the doubt.

## 2. TinyASR

### With the new licence
- Own code may stay closed, the app may cost money, and the Play Store is no conflict [R]. Duties: the licence text, and a note that we changed files.
- **To do:** move the pin in `murmurink/speech/setup.py` to `ded454f` or later; build again, so that `engine-source.tar.gz` and the two copies of `LICENSE` are new;
  change our own GPL marks (`browser/README.md`, `android/engine/rust/engine/Cargo.toml`, `browser/port/`, `web/engine/threads.js`, test page). I changed nothing.
- **Keep a copy** of that commit with its date. The Apache grant is "irrevocable" (sections 2 and 3), so a later change should not take it back [R].
- **Left over:** three other people contributed (GitHub: `bigbruno` to the x86 kernels, `morethanwords` to the web demo, `miletskiy` to the package file). I found no public word that
  they agreed to the change. Small risk [R]; [L] if you sell. Our `threads.js` follows that web demo.
- "Trained primarily on YODAS" leaves other sources unnamed, and uploaders on YouTube can mark a video wrongly. Credit YODAS.

### If we stayed on the old GPL version
Quotes are from the GPL text in `models/speech/tinyasr/source/LICENSE`.

| Part | Source under the GPL? |
|---|---|
| TinyASR with our patches, `browser/port/`, `threads.js` | yes [R] |
| Android library `libkhatt_engine.so`, with our harakat **and handwriting learning** compiled in | yes, the whole library: "You must license the entire work, as a whole, under this License" (5c) [R] |
| Kotlin app that loads this library | probably yes [R] [L] |
| Page and JavaScript that talk to the engine by messages | open. An "aggregate" of "separate and independent works" is excepted, but the page is built around the engine [L] |
| Browser programs for harakat and learning (files of their own) | arguably no [R] |
| Fonts, word lists, the reader | arguably no, they are data with their own licences [R]. In one app file the reader is a problem anyway |

- **Only on a server:** "Mere interaction with a user through a computer network, with no transfer of a copy, is not conveying" (section 0). Then no source has to be offered [R]. Our browser version does hand over copies.
- **Money:** allowed. "You may charge any price or no price for each copy that you convey" (section 4). But every buyer may pass it on for free.
- **Stores:** "You may not impose any further restrictions" (section 10) is what the FSF used
  [against Apple's store](https://www.fsf.org/blogs/licensing/more-about-the-app-store-gpl-enforcement) (GPL 2, same idea). For one day TinyASR had an extra permission
  for stores ([8bdecc4](https://github.com/dkaraush/tinyasr/commit/8bdecc4)). It was replaced by Apache 2.0.
- **Offer of source:** for downloads, "equivalent access to the Corresponding Source in the same way through the same place at no further charge" (6d), with "clear directions next to
  the object code". It must hold "all the source code needed to generate, install, and (for an executable work) run the object code and to modify the work, including
  scripts": the exact version, our patches, the build scripts, versions of the tools, the licence text. The written offer "valid for at least three years" (6b) is for physical products.
  Today's `engine-source.tar.gz` lacks our Android library.

### Other engines
FLEURS figures are the authors' own, measured in different ways, so compare roughly.

| Engine | Licence | Languages of ours | Errors by its authors |
|---|---|---|---|
| **TinyASR**, 30 to 32 MB a pack | Apache 2.0 | all | words: Arabic 5.0%, English 7.8%, Urdu 13.1% ([table](https://github.com/dkaraush/tinyasr#models)) |
| [Pravega v1](https://huggingface.co/dheeyantra/pravega-streaming-asr-v1), 298 M weights | CC BY 4.0, code Apache 2.0 | all | **letters**, live: Arabic 17.0 to 19.8%, English 14.4 to 16.3%, Urdu 8.6 to 10.1% |
| [Moonshine tiny Arabic](https://huggingface.co/moonshine-ai/moonshine-streaming-tiny-ar), 27 M | MIT | Arabic | words 12.6% |
| [FastConformer Arabic](https://huggingface.co/nvidia/stt_ar_fastconformer_hybrid_large_pc_v1.0) | CC BY 4.0 | Arabic | words 8.2%; we measured it as too slow live (`speech.md`) |
| [Nemotron 3.5](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b), 600 M | OpenMDW-1.1 | Arabic, English | Arabic words 12.6 to 13.2% |
| [Urdu Zipformer](https://github.com/mwzkhalil/Urdu-Streaming-ASR), 20 M | code Apache 2.0, weights "their own applicable terms" | Urdu | words 28.0% |

None is a better choice. Stay with TinyASR.

## 3. The Arabic handwriting reader

### What I found [F]
- Page, files, all three commits and the discussions: no licence. The author's other three models name one (two Apache 2.0, one CC BY-NC 4.0).
- No base model: "trained from scratch". The same weights (same SHA-256 of the source file) are the older release `legacy-v2-cnn-ctc-20261027` of the author's
  [arabic-htr-v2](https://huggingface.co/rakansuliman/arabic-htr-v2/tree/legacy-v2-cnn-ctc-20261027). That tag states no licence either. The Apache licence there belongs to the newer, different model.
- Training data, by the [collection's own page](https://huggingface.co/datasets/TheSeniorTeam/Arabic_Manuscript_Collection_Dataset): "The two CC BY-NC-SA subsets make any combined use **non-commercial**."

| Data | Terms |
|---|---|
| Omar-al-Saleh | CC BY 4.0 |
| Muharaf | CC BY-NC-SA (4.0 on Hugging Face, 2.0 on Zenodo) |
| AraMs-28k | CC BY-NC-SA 4.0 |
| KHATT | "non-commercial research use, no redistribution" ([KHATT site](https://khatt.ideas2serve.net/)) |
| AHDQ | MIT, by the collection's page; not checked on Kaggle |
| Makhzan | "Not yet verified ... Treat as all-rights-reserved until checked" |

### What is allowed without a licence
- GitHub's rule of thumb: "without a license, the default copyright laws apply" and "no one may reproduce, distribute, or create derivative works from your work"
  ([docs](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)).
- Hugging Face's terms: for a public repository "you grant each User a ... license to use, display, publish, reproduce, distribute, and make derivative works of your Content
  through our Services and functionalities" ([terms](https://huggingface.co/terms-of-service)). I read this as use on their site, not in our app [R] [L].
- So: trying it privately is a low risk; passing it on is not covered [R]. Whether weights are protected by copyright at all is open [L].
- Do restrictions of the data reach the weights? Creative Commons: following NC "would require that all stages, from copying the data during training to sharing the trained
  model, must not be for commercial gain", but only where "copyright permission is required"
  ([guidance](https://creativecommons.org/using-cc-licensed-works-for-ai-training-2/)). Unsettled [L].

### Option A: ask the author
Useful for a free app, not enough for a paid one. Draft, **not sent**; to post in the "Community" tab of the model page:

> Hello, and thank you for publishing arabic-htr-small. It finds letters in modern handwriting better than the other small models I tried.
>
> The model page names no licence, so I don't know what is allowed. Could you tell me, or add it to the page:
> 1. Under which licence are the weights and the code (for example Apache 2.0, like your arabic-htr-v2)?
> 2. May I convert the weights to another format and include them in an app that I give to other people? Does the answer change if the app costs money?
> 3. The training data includes Muharaf and AraMs-28k (CC BY-NC-SA) and KHATT (research use). Did you agree anything with their owners about models trained on them?
> 4. Is there, or could there be, a version trained only on the parts that allow commercial use, such as Omar-al-Saleh?
> 5. How would you like to be credited?
>
> Thank you!

### Option B: a ready-made replacement
"Ours" is letters wrong on 120 lines of SAQR / 39 lines of KHATT, from `faster-learning.md`; the present reader has 25.0 / 9.5%.

| Reader | Licence | Trained on | Letters wrong, by its authors | Ours | Size, phone browser |
|---|---|---|---|---|---|
| [FixFips/arabicocr-khatt](https://huggingface.co/FixFips/arabicocr-khatt) | MIT | **KHATT only** | KHATT 6.1% | 23.6 / 7.4% | 15 M; possible but slow |
| [Kraken small](https://doi.org/10.5281/zenodo.21788405) | Apache 2.0 | Muharaf, RASAM, others, private sets | Arabic 13.6% | 32.6 / 23.9% | 3.2 M; yes |
| [Kraken tiny](https://doi.org/10.5281/zenodo.21788403) | Apache 2.0 | the same | Arabic 20.1% | 38.9 / 31.7% | 0.7 M; yes |
| [Tarjama mobile](https://huggingface.co/ahmedsamirtarjama/arabic-ocr-cpu-mobile) | Apache 2.0 | KHATT, Muharaf, AraMs, others | KHATT 39%, Muharaf 45% | 35.8 / 30.2% | 8 MB; yes |
| [sdkv2/muharaf](https://huggingface.co/sdkv2/muharaf-arabic-ocr) | MIT | **Muharaf** | Muharaf 17.0%; 13.3% with helpers | 46.5 / 34.5% | 4.3 M; yes |
| [HAFITH](https://huggingface.co/mdnaseif/hafith), [arabic-htr-v2](https://huggingface.co/rakansuliman/arabic-htr-v2) | Apache 2.0 | manuscripts with Muharaf and KHATT | KHATT 11.2%; own mix 12.3% | not tested | 640 to 700 M; no |
| [arabic-ocr-nano](https://huggingface.co/ahmadsy/arabic-ocr-nano), [PG-OCR Arabic](https://huggingface.co/loay/pg-ocr-arabic-v1) | CC BY-SA 4.0; Apache 2.0 | print | both say: not for handwriting | not tested | small; wrong job |

"Yes" and "possible" are guesses from size; no phone was tested. A clear licence on the weights does not clear the data. If one must be chosen now for a **free** app, Kraken small has the
clearest papers: it lists its public data (some sets are private) and was paid for by EU research projects. It misreads far more, and whether our learning still works with it is not tested.

### Option C: our own (recommended)
- **Data that allows commercial use:** SAQR (CC BY 4.0, 2,263 lines, 1,575 of them for training, modern writers); [Omar-al-Saleh](https://huggingface.co/datasets/U4RASD/omar-al-saleh-manuscripts-segments)
  (CC BY 4.0, 15,969 training lines, but **one writer**, 1951 to 1965; the page wants an account and contact details, so you would have to do that step); lines
  that we draw ourselves from open fonts. A search found no other set of modern writers with CC BY or CC0. HICMA is CC BY-NC.
- **Not:** Muharaf, AraMs, KHATT, or answers of the present reader as teaching material.
- **Work:** `faster-learning.md` estimates 18 to 54 hours of computing on this laptop for a 2 M reader, and one to three weeks in all. It would run in a phone browser (2 M weights).
- **Risk:** few modern writers. A published reader had 26% letter errors with 100 real lines, 13% with 1,000 (same file). The learner knows the text of the page and mainly
  has to **find** letters, so it may need less than a full reader [R]. SAQR is also our test set and must be split by writer.
- **More data:** pages that people write for this purpose and give us with written consent.

## 4. The planned readers and harakat

| | Licence [F] | Training data [F] | Risk [R] |
|---|---|---|---|
| [PP-OCRv6 small](https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec) (English) | Apache 2.0 | "curated large-scale dataset", "synthetic generation and real-world collection" ([paper](https://arxiv.org/html/2606.13108)); no names | **low to medium.** Known company, widely used, licence is clear. Nobody outside can check the data |
| [pg-ocr-urdu-v1](https://huggingface.co/loay/pg-ocr-urdu-v1) (Urdu) | Apache 2.0 | nothing said on its page or that of its shared parts | **medium.** One person, days old. Harder to defend if somebody complains |
| Ichkil (harakat) | MIT | names a CC BY-NC set | **low in a free app, medium in a paid one** |

- An Apache licence gives only the rights that its author has, and comes without a guarantee. A complaint could force us to take the model out. Keep each reader exchangeable.
- **Does it fit?** PG-OCR Urdu: "It is **not** intended for free-form cursive handwriting." Its 1.47% error rate is for printed pages. PP-OCRv6 small reads 61.1% of English handwritten
  samples correctly in its authors' own test. Test both on real pages before more work goes in.
- **Urdu:** if PG-OCR fails, the paper [CER-HV](https://arxiv.org/html/2601.16713v3) reports 6.7% letter errors on Urdu handwriting (NUST-UHWR). I found no
  licence for its weights and did not check that data's terms.
- **Harakat for a paid app:** [Tashkeel Nano commercial](https://huggingface.co/ahmadsy/tashkeel-nano-1p1m-commercial), Apache 2.0, "trained only on data that permits commercial use".
  It makes 1.3 to 1.8 times as many wrong words (`docs/tickets/H2.md`). Its sources are GPL-2.0 and CC BY-SA, and its page calls that question open too. Or ask Ichkil's author for a version without Sadeed.

**Play Store [F]:** the developer agreement has you warrant "all Intellectual Property Rights in and to Your Product(s)"
([11.1](https://play.google/intl/en/developer-distribution-agreement.html)), and Google may ask for "evidence of their rights to use copyrighted content"
([policy](https://support.google.com/googleplay/android-developer/answer/9888072)). For the present Arabic reader we have none.

## 5. Notices to show

One page "Licences", reached from the menu, in website and app, readable offline. Full texts of Apache 2.0, MIT and OFL 1.1 once each below the list (the MIT text with each copyright line).
For the state **after** the pin has moved, AG News is gone and the Arabic reader is out:

```
This app uses the work of others. Thank you.

SPEECH RECOGNITION
TinyASR and its language models, by dkaraush and contributors. Apache License 2.0. Changed: timing, loading, and calculation
for more processors. https://github.com/dkaraush/tinyasr
Trained primarily on YODAS v3 (ESPnet), Creative Commons Attribution. https://huggingface.co/datasets/espnet/yodas3
Silero VAD. Copyright (c) 2020-present Silero Team. MIT License. https://github.com/snakers4/silero-vad

HARAKAT
Ichkil 0.3.0, by Maaouia BenHamed. MIT License. Changed: stored with 16-bit numbers. https://huggingface.co/ichkil/ichkil

FONTS (cut down to the characters needed)
Amiri. Copyright 2010-2022 The Amiri Project Authors (https://github.com/aliftype/amiri). SIL Open Font License 1.1.
Aref Ruqaa. Copyright 2015-2020 The Aref Ruqaa Project Authors (https://github.com/alif-type/aref-ruqaa), with Reserved Font
Name EURM10. SIL Open Font License 1.1.
Noto Nastaliq Urdu. Copyright 2022 The Noto Project Authors (https://github.com/notofonts/nastaliq). SIL Open Font License 1.1.
Caveat. Copyright 2014 The Caveat Project Authors (https://github.com/googlefonts/caveat). SIL Open Font License 1.1.
Mynerve. Copyright 2022 The Mynerve Project Authors (https://github.com/carolinashort/MyNerve). SIL Open Font License 1.1.
Playpen Sans Arabic, as centre lines of its letters. Copyright 2023 The Playpen Sans Project Authors
(https://github.com/TypeTogether/Playpen-Sans). SIL Open Font License 1.1.
Homemade Apple. Copyright (c) 2010 by Font Diner, Inc. All rights reserved. Apache License 2.0. Changed: fewer characters.

WORD LISTS
Counted in sentences of Tatoeba (https://tatoeba.org, CC BY 2.0 FR) and in articles of Wikipedia
(https://www.wikipedia.org, CC BY-SA 4.0, by its authors).

SAMPLES (website only)
Speech: FLEURS, Google, CC BY 4.0. https://huggingface.co/datasets/google/fleurs
Handwritten page: SAQR, Kasem et al., 2026, CC BY 4.0, enlarged and put on an empty sheet. https://doi.org/10.5281/zenodo.21800019
CC BY 4.0: https://creativecommons.org/licenses/by/4.0/

PROGRAM LIBRARIES
Rust standard library. Copyright (c) The Rust Project Contributors. MIT or Apache License 2.0.
Android app only: AndroidX, The Android Open Source Project, Apache License 2.0. Kotlin standard library, JetBrains, Apache License 2.0.
serde_json, serde_core, itoa, memchr, zmij: MIT License.
```

Add when used: PP-OCRv6 (PaddlePaddle Authors, Apache 2.0), PG-OCR Urdu v1 (loay, Apache 2.0). **If the pin does not move:** TinyASR stays "GNU GPL 3.0 or later, no warranty", with the GPL text and a link
to the complete source. **Not finished:** the copyright lines of the five MIT libraries, and the smaller libraries that AndroidX brings along; let the
build of the release write both lists.

## For a lawyer
1. Weights trained on non-commercial data: may a paid app contain them if their author says MIT? (Ichkil, most Arabic readers)
2. Does Hugging Face's user-to-user permission reach use outside their site?
3. Is TinyASR's change of licence safe without a public word from the other contributors?
4. Letter centre lines taken from an OFL font: a changed font, or data?
5. Is imitating handwriting covered by patents? My searches showed several US patents on Arabic handwriting synthesis (for example US 10,140,262). I did not read them.
6. Privacy, consumer and tax rules for a paid app. Not looked at here.

## Not checked
Zenodo (refused automated requests; I used the DOI register), Kaggle, KHATT's full licence (sent only on request), the GPL FAQ (only partly readable), pages that need an account.
No model was downloaded or run for this.
