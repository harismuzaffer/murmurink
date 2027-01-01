# Cleaning up a finished sentence (ticket C1)

**Build one thing: at the end of a sentence, let the recogniser list its other readings, and let a small language model choose among them.**
It cannot invent text. Changed at once: about 1 word in 200, which repairs 3.4% of the wrong words and replaces 0.34 right words in 1,000. Less certain
changes are only suggested. So the gain is real but small: 15.2 wrong words in 100 become 14.7, or 14.2 if the user accepts all suggestions.
- **It is still too slow in Arabic and Urdu:** about 2.3 s for a normal sentence, over 5 s for the slowest ones. Make the wide reading cheaper first (section 5).
- **First at the sentence end only.** A look at each pause found little more, and the end disagreed with 5 of its 13 changes.
- **Server first, not in the first Android version:** 165 MB more for each language, and its speed on a phone is not measured.
- **Not worth building:** more rules for repeats and fillers, a punctuation model. A general model that rewrites was **not tried** (section 6).

Research only: nothing in the app was changed. All speech is recorded clips of other people; nobody dictated for this.

## 1. What goes wrong
1,005 clips, 18,204 words, live text as in the app (fed in steps of 0.1 s, without expected phrases, before phrase and slip fixes). `testdata/` was not used.

| Wrong words in 100 | Arabic | English | Urdu |
|---|---|---|---|
| Read aloud (FLEURS dev) | 8.3 | 10.8 | 14.9 |
| Read aloud (Common Voice dev) | 5.9 | 14.3 | 11.3 |
| Free speech (Egyptian TV; AMI meetings; UrduSpeech) | 41.5 | 24.8 | 15.1 |

| Kind of error | Words | Share | What could repair it |
|---|---|---|---|
| Another word, similar (half of the letters or more) | 1,084 | 39% | other readings + context |
| Another word, not similar | 670 | 24% | partly the same |
| Word missing | 314 | 11% | hardly anything |
| Words joined or split | 206 | 7% | other readings |
| Number written differently ("8", "eight") | 147 | 5% | mostly not an error |
| Spelling only (hamza, taa marbuta, ں) | 134 | 5% | the same method; in Egyptian often a matter of taste |
| Word added | 98 | 4% | other readings |
| Filler or repeat that was said and **left out** | 119 | 4% | nothing to repair: the reader is glad |
| **Repeat still written** | 10 | 0.4% | slips.py has this already |

- **Repeats, fillers:** the recogniser drops them itself, as F2 found. There is almost nothing left to win.
- **Marks:** the last word lacked its full stop in 18 of 671 clips, all Urdu. Of about 12,000 words in the read clips, some 50 had a full stop too many, about
  275 a missing comma (often a matter of taste). English capitals: 60 missing, 67 too many in 4,730 words, partly names and titles.
- **Limit of the method:** always choosing the best of 16 readings would remove 27% of the wrong words. Simply taking the recogniser's new favourite
  is not safe: on the first 142 English clips it repaired 85 words and damaged 63.

## 2. The method
1. Read the finished sentence again with a wider search (beam 16 instead of 4) and keep all its readings.
2. Each difference to the live text is a candidate. Allowed: 1 or 2 words become 1 or 2 similar ones; the stump of the next word may go ("adult. adulthood").
   Never: numbers, words said twice, plain removals or additions. So "very very good" and "شيئا فشيئا" cannot be touched.
3. Two scores: how much the recogniser prefers it, and how much more likely the sentence becomes for the language model. A formula with six numbers makes
   one certainty of them. Without the language model, at 0.8, it repairs 87 words instead of 180 and makes 18 worse instead of 11.

Model: [Goldfish](https://huggingface.co/goldfish-models/urd_arab_1000mb), one for each language, 125 million parameters, Apache-2.0 on its card, plain weights
(loaded without any code of theirs). Trained on web text (OSCAR, NLLB and others).

## 3. Results
962 clips, 17,477 words, 2,650 wrong. Each half was judged by a formula learned on the other half; the same sentence is never in both.
"Right words replaced" counts every right word that went, also when another one was repaired by the same change.

| Certainty at least | Changes | Better / worse / neither | Wrong words repaired | Right words replaced, per 1,000 |
|---|---|---|---|---|
| **0.95: do at once** | 89 | 73 / 4 / 12 | 90 (3.4%) | **6 = 0.34** (95% range 0.13 to 0.75) |
| 0.9 | 149 | 109 / 8 / 32 | 133 (5.0%) | 12 = 0.69 (0.35 to 1.2) |
| **0.8: suggest** | 211 | 151 / 10 / 50 | 180 (6.8%) | 15 = 0.86 (0.5 to 1.4) |
| 0.7 | 273 | 182 / 20 / 71 | 218 (8.2%) | 26 = 1.49 |

- At 0.95 the aim of under 1 in 1,000 is met even at the edge of the range. At 0.9 it is probable, not proven. By language at 0.95: Arabic 0.46, English 0,
  Urdu 0.66 (few cases each).
- Between 0.8 and 0.95 lie 122 changes: 78 better, 6 worse, 38 neither (a wrong word becomes another wrong word). Good enough to suggest, not to apply.
- **Where it helps** (at 0.9): read speech 7 to 9% of the wrong words; free speech only 1 to 3%.
- Good: "leading [neurogical → neurological] disease", "[وفضائع → وفظائع] الحرب", "اولین [گیسز → کیسز]". Bad: "[حقابله → هقابله]" (Egyptian, a matter of
  taste), "[Baba Shayam → Babashayam]", "[الرومن → الرومان]". Names and dialect are the weak spot; own words must be protected.
- I changed the rule for removals after reading the first 306 clips of both halves. On the 656 clips after that: at 0.95 56 repaired and 3 worse, at 0.9 93 and 5.
  So no sign of a rule that fits only the clips I had read.

## 4. At a pause or at the sentence end?
Test half, 9,693 words, 1,517 wrong, certainty 0.9. Only 118 pauses of 0.5 s lie inside these clips, so this is weak evidence.

| | Repaired | Worse |
|---|---|---|
| Sentence end only | **62** | 0 |
| Pauses of 0.5 s only | 12 | 0 |
| Pauses of 0.3 s only (332) | 16 | 0 |
| Both, the end leaves pause changes alone | 66 (computed) | 0 |

- Of 13 changes at 0.5 s pauses that stayed in place, the end agreed with 8, chose another word for 1 and would take back 4, 3 of which were good. So if pauses
  are added, **the end must never take a change back**; otherwise words change twice and get worse.
- At 0.3 s, 11 of 38 changes touch words that are not settled yet, and the recogniser changed 6 places itself. 0.5 s is the shortest sensible pause, and
  only settled words may be changed there.
- No full stop and no capital from a pause: the trial compared without the last mark, and the method never adds marks.
- "on Monday … no, on Tuesday": not measured, the clips have no such case. slips.py already looks across pauses.
- **The user's idea is right for long dictation without sentence ends.** Build the end first, then add: after 0.5 s of silence, if at least 5 words
  have settled since the last look. Judge it with real dictation.

## 5. Cost
| | Measured on this laptop, while other programs were running |
|---|---|
| Wide reading, beam 16 | for each clip (median 7 to 8 s) 1.8 s of processor time in Arabic, 0.6 s in English, 2.0 s in Urdu; 95%: 4.6, 1.6, 4.6 s |
| Language model, 8-bit, 2 threads | 0.28 s (English) and 0.35 s (Arabic) for a sentence with candidates, median; 95%: 0.9 s |
| Its size | 165 MB for each language (143 MB packed) + 4 MB word list; scores nearly the same as the full model (correlation 1.000) |
| Its memory | 250 to 260 MB for each language |

- **Server (2 processors, 1.8 GB, 374 MB used):** one model fits; load it for the language in use and keep only one, as three would be about 750 MB. The
  sentence is ready after about 1 s in English and 2.3 s in Arabic and Urdu (medians added up; not measured as a whole, nor on the server). The aim was 1 to 2 s.
- **To make it cheaper:** beam 8 took less than half the time of beam 16 on the first 40 Arabic and Urdu clips, and its best reading is nearly as good (Arabic read
  speech: 4.5 instead of 3.9% errors at best, Urdu 11.5 instead of 10.7%). The choice itself was only tried with beam 16.
- **Live text goes first:** one thread of its own at low priority, scored text by text, so it can stop between two texts. If speech goes on, wait; if the next
  sentence ends first, drop the older one. That the live text stays as fast is **not measured**; it must be the first test.
- **Two looks instead of one** cost about twice as much, as each reads the open sentence again.
- **Phone, Android app:** the reading runs in A1's engine. The model would need 165 MB for each language, about 500 MB for three, because the app has no
  internet permission and carries everything. Its speed, heat and memory on a phone are not measured. **Leave it out of version 1**, but keep the `fix` message in
  the bridge, so that it can come later. A smaller model comes first then: 4-bit weights or a smaller Goldfish; neither was tried.
- **Browser:** the same size as a download, and one thread is already busy with speech. No.

## 6. Other ways
| | Finding |
|---|---|
| General small model that rewrites (Qwen3 0.6B, Apache-2.0) | **Not tried**, stopped for time. Published: 8 to 70 billion parameters without training made good English recognition worse (2.2% to 7.1% errors or more), a model trained for it did better (1.6%) [1]. A trained model limited to the recogniser's readings also lowered errors (2.79 to 2.42%) [2] |
| Punctuation model for 47 languages (Apache-2.0) [3] | Page does not name Urdu, trained on news, its author says probably not ready for real use; our marks are already good |

## 7. To build
0. Repeat the count of section 3 with beam 8 and the 8-bit model. If it holds, go on; if not, only English is fast enough.
1. Engine: a function that returns all readings of a stretch of sound. The trial version is about 40 lines on today's `beam_tdt` and `beam_rnnt`; the engine must
   keep the sound of the open sentence.
2. `murmurink/fixes/context.py` with the rules of section 2, `sure` from 0.95, otherwise a suggestion from 0.8, `reason: "context"`; own words and phrases win.
   onnxruntime and tokenizers would be new packages for the server.
3. A switch in Settings, and count on the page how often people undo. If more than 1 change in 10 is undone, raise the limit.
4. Test before release: live text as fast as before on two processors; the same numbers on `testdata/`, which is still unused.

## 8. Not checked
The user's own voice; real dictation; the effect together with phrase fixes, own words and "Follow my language"; the 8-bit model's decisions (only its scores); the
server; a phone. No native speaker read the changes. References contain mistakes and spellings of their own, so some "worse" is not worse, and some "better" may be luck.

[1] arxiv.org/abs/2405.15216 [2] arxiv.org/abs/2409.09554 [3] huggingface.co/1-800-BAD-CODE/punct_cap_seg_47_language
Data: FLEURS and AMI and UrduSpeech (CC BY 4.0), Common Voice (CC0), Casablanca (CC BY-NC-ND, measuring only). The formula's six numbers were partly learned on
Casablanca clips: learn them again without it before release. Trial code: `~/.cache/khatt-scratch/c1/code/` (`final.py`, `strict.py`, `when.py`).
