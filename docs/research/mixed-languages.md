# Mixed languages: speak Arabic, English or Urdu without choosing (ticket M2)

**Doable for whole phrases, not for words inside a sentence.** Build "the chosen language is the starting guess" first: words are written at
once in the set language, a small detector listens alongside, and only when it is clearly sure is the phrase read again and replaced.
No open model that fits our limits writes Arabic with English words in it. Research only: nothing in the app was changed.

## Test sound
| Set | What it is | Licence |
|---|---|---|
| Common Voice 17 (ar, en, ur, Indian English), FLEURS dev (ar, en, ur) | real, one language | CC0, CC BY 4.0 |
| [UrduSpeech](https://huggingface.co/datasets/ASLP-lab/UrduSpeech) benchmark: 60 Urdu clips with English, 25 of Pakistani English | real, mixed; from YouTube and TV | CC BY 4.0 on its card |
| [ASR_Code_Switch](https://huggingface.co/datasets/Perle-ai/ASR_Code_Switch): 40 Saudi and 40 Egyptian sentences full of English | mixed, chosen by its authors to be hard | MIT on its card |
| [CS-YODAS](https://huggingface.co/datasets/byan/cs-yodas) Arabic, 98 clips | real, mixed; its transcripts are often wrong | CC BY-NC: measuring only |
| Joined clips: 12 files of 6 phrases, once with pauses of 0.7 s and once with 0.08 s | **made by us**: other people and languages in turn, not real mixed speech | CC0 |

`testdata/` was not used. FLEURS English came with shifted transcripts from our download; it is used for detection only.

## 1. How much speech does the detector need?
tinylid (4.4 MB, part of the TinyASR library we ship; GPL-3.0-or-later like it) names the language. 305 one-language clips, wrong answers in %:

| Speech heard | tinylid alone | how sure the three recognisers are | both together |
|---|---|---|---|
| 0.5 s | 24 | 30 | 15 |
| 0.8 s | 16 | 21 | 8.5 |
| 1.2 s | 11 | 13 | 3.6 |
| 2 s (260 clips) | 6.5 | 10 | 0.8 |
| 3 s (207 clips) | 5.3 | 5.8 | 0 |

- tinylid's usual error is accented English taken for Urdu: 28% of Indian English is wrong at 1.2 s and still 29% at 3 s. Arabic against Urdu
  is rarely confused (4 of about 200 at 1.2 s). "Both" uses a weight that was picked on these same clips, so it is a little too good.
- So whoever waits for a sure answer waits over a second. **Option (a), detect first and then write, misses the 500 ms target by design.**

## 2. The ways to switch between phrases
| | What the user sees | Cost |
|---|---|---|
| (a) detect, then write | nothing for 1 to 2 s at each phrase | one recogniser |
| (b) two or three live recognisers side by side | right words soonest | two to three times today's processor use, which already fills two processors: not possible (computed, not run) |
| (c) **Auto**: go on in the last language, check at 0.5, 0.8, 1.2, 2, 3 s, replace if wrong | wrong words for about a second after a change | table below |
| (d) **Starting guess** (the user's idea): the same, but leave the set language only if tinylid gives it under 50% *and* the other wins clearly; first check at 0.8 s | as today, until a real change | table below |

**Auto, joined clips**, word errors with the pack of each phrase known beforehand as the best case:

| | Right pack known | Auto | Phrases left in the wrong language | One pack for everything (ar / en / ur, 4 files) |
|---|---|---|---|---|
| Pauses | 9.6% | 11.9% | 1 of 72 | 86 / 69 / 38% |
| No pauses, checks only after a pause | 9.9% | 33.9% | 20 of 72 | |
| No pauses, also checked every 0.8 s inside a phrase | 9.9% | 18.0% | 2 of 72 | |

**Starting guess, switching rule** replayed on the detections above, limits picked on half of the clips, numbers from the other half:

| | Starting guess (first check 0.8 s) | Auto's limits (first check 0.5 s) |
|---|---|---|
| Left the right language: plain speech / accented English | 1 of 120 / 0 of 32 | 9 of 120 / 5 of 32 |
| Left it: Urdu or Arabic with English words (both halves together) | 20 of 140 | not counted on both |
| Found a real change, phrases over 2 s: by 0.8 / 1.2 / 2 / 3 s of speech | 68 / 85 / 94 / 95% | 89 / 92 / 94 / 94% |
| Checks per phrase that need recogniser passes | 0.5 | 4 |

Of those 20, 13 are Urdu clips, 9 of which really begin with English; 7 are Arabic sentences that are full of English.

**Staying in the set language** (12 clips each, the app's settings, word errors in %; TinyASR's clock was the program's own processor time, so that other load
does not matter):

| | ar CV | ar FLEURS | en CV | en FLEURS | Indian en | Pakistani en | ur CV | ur FLEURS | Urdu + English | Arabic + English |
|---|---|---|---|---|---|---|---|---|---|---|
| Today | 1.3 | 4.1 | 6.6 | 13.1 | 13.6 | 27.3 | 17.7 | 9.4 | 23.9 | 42.2 |
| Starting guess | **6.3** | 4.1 | 5.9 | 13.1 | 13.6 | 28.0 | 17.7 | 9.4 | 22.7 | **46.1** |
| Clips left | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 1 |

Without a switch the words are the same. Each wrong switch costs a whole phrase, which is what the two bold numbers show.

**Delay at speaking speed**, two processors (`taskset`, 2 threads), laptop on battery and nearly quiet (load 0.7 to 5), two rounds, joined clips.
Milliseconds from the end of a word until it is right on screen, median / 95th percentile, both rounds. Negative: guessed before it was finished.

| Set language spoken | Today | Starting guess |
|---|---|---|
| Arabic, 27 words | -138 / 90, -149 / 11 | -138 / 240, -146 / 71 |
| English (half Indian), 61 words | -146 / 742, -155 / 726 | -148 / 866, -157 / 775 |
| Urdu, 44 words | -126 / 163, -132 / 145 | -112 / 161, -143 / 117 |

| First 4 words after a real change | Starting guess | Auto |
|---|---|---|
| Pause before it (3 files) | median 95 to 444, 95% 840 to 1144 | median -58 to 195, 95% 511 to 929 |
| No pause, with the check inside phrases (2 files) | median 292 to 332, 95% 820 to 2223 | median -16 to 277, 95% 729 to 1540 |

- **Staying costs almost nothing:** the same median, 95th percentile 24 to 150 ms worse in Arabic and English, no worse in Urdu.
- **A change does miss the 500 ms target**, in both designs. Wrong words are visible until then.
- Processor: about 0.05 s more per second of speech, on top of 0.4 to 0.8 (one thread). A check costs about 15 to 30 ms, 170 to 280 ms when the
  recognisers are asked too. In the busy laptop (load 12 to 24, both threads on one real core) Auto had 95th percentiles of 0.9 to 1.9 s.
- Memory, measured on loading: tinylid 10 MB, English pack 44 MB, Urdu pack 54 MB. All three packs with tinylid: 236 MB for the whole test program.
- Judging on a second thread was tried and dropped: on two processors the live text got slower (571 against 154 ms, one file, busy laptop).

## 3. Switching inside a sentence
What our packs do with real mixed speech, whole clips read at once with the best search:

| | Word errors | English words in English letters | Arabic-script words right |
|---|---|---|---|
| Urdu with English, **Urdu pack** | 25% | **47%** (121 of 255) | 86% |
| Saudi / Egyptian with English, **Arabic pack** | 40 / 48% | **0.4%** (2 of 455) | 83 / 74% |
| CS-YODAS Arabic (poor transcripts) | 63% | 1% (2 of 171) | 61% |

- **The Urdu pack already mixes**: "آپ کو پتہ ہے میں glow کی دیوانی ہوں". Many of its misses are the same word in Urdu letters (پلیز).
- **The Arabic pack writes English words in Arabic letters** ("بروسس" for process). A reader understands it, but it is not the wish. TinyASR lets
  Arabic write English letters, so this is how it was trained; telling it which words to expect (W2) may help for known words, not tried.
- "I will meet you after صلاة الجمعة insha'Allah" is therefore not possible today. A language detector cannot do it: one word is too short.

Open streaming models (sizes and dates from their own pages, numbers marked * are the authors'):

| Model | Date, size, licence | Languages | Verdict |
|---|---|---|---|
| [Nemotron 3.5 streaming](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b) | June 2026, 600 M, OpenMDW-1.1 | ar, en; **no Urdu** | **Tried** (int8, 320 ms, `auto`), Saudi set: 59% errors, 1 of 271 English words, 3.0 s of processor per second, 1.06 GB. No |
| [Pravega v1](https://huggingface.co/dheeyantra/pravega-streaming-asr-v1) | Dec 2026, 298 M, CC BY 4.0 | ar, en, ur | Language must be given; own Latin plus native letters for mixed speech; characters wrong 34%* on Hindi-English, 17 to 20%* on Arabic; 1.2 GB. Not tried |
| [Trelis streaming 1](https://huggingface.co/Trelis/streaming-transcription-1) | Dec 2026, 2.35 B, Apache-2.0 | ar, en, hi | 35%* errors on Egyptian-English; 480 ms steps. Too large |
| [Voxtral Realtime](https://huggingface.co/mistralai/Voxtral-Mini-4B-Realtime-2602) | early 2026, 4 B, Apache-2.0 | ar, en, hi | Wants a 16 GB graphics card* |
| [Urdu Zipformer](https://github.com/mwzkhalil/Urdu-Streaming-ASR) | Oct 2026, 20 M, CC BY 4.0 | ur | 33%* on mixed Urdu; weights only after approval |

## 4. A larger model that corrects the phrase after a pause
| Model | Size, licence | Covers | On two processors |
|---|---|---|---|
| Whisper large-v3-turbo | 809 M, 1.6 GB file, MIT | all three | **Tried** (int8, 2 threads): 53 and 58 s of processor for two phrases of 10 s, over 30 s of waiting; about 1.2 GB; 4 of 15 English words in English letters |
| [Qwen3-ASR 0.6B](https://huggingface.co/Qwen/Qwen3-ASR-0.6B) | 938 M in all, Apache-2.0 | no Urdu | not tried |
| [Jais-ASR](https://huggingface.co/IFM/Jais-ASR), [Sawt](https://huggingface.co/bnsaid/sawt-asr-ar-en-2b-v1) | 5.7 B and 2 B, Apache-2.0 | Arabic with English; no Urdu | not tried, too large; Sawt states 24% errors on Saudi mixed speech |

**No** for the server (1.8 GB for the whole app) and, assumed from the size, no for a phone. It would also change words long after they were read.
It becomes interesting only with a graphics card, or if a small model for Arabic with English appears. Training one is a project of its own.

## 5. Recommendation, in stages
1. **Starting guess (d), between phrases.** Three settings stay as they are; add one switch, "notice other languages", on by default if stage 1 holds up
   with real microphones. Prefer it to Auto: it costs less, leaves the set language far less often by mistake, and is as fast as today at the start.
   "Auto" can later be the same code with looser limits, for people who really change all the time.
2. **The check inside a phrase**, for changes without a pause. Only for users who turn on "mixed", since it costs more and changes more text.
3. Arabic with English words: wait for a model. Until then a list of expected English words (W2) is the only cheap step, to be tested.

**When it goes wrong the user sees:** a phrase that starts in the wrong language and is rewritten after about a second; very short phrases ("yes", "نعم")
that stay in the set language; an Arabic or Urdu phrase that begins with English words and is then read as English as a whole.

**In the browser** (if recognition moves there): the first pack is a download of 31 MB, tinylid 4 MB more, each further pack 31 to 32 MB (gzip, measured).
Load another pack when tinylid first points to it, so nobody pays for languages they do not speak; the first change then waits for the download.
Memory per pack is the same as here (44 to 54 MB). Agent D1's trial had Arabic alone keep one WebAssembly thread 100% busy on this busy laptop, so a
check would delay the live text there, unless it runs in its own worker. Phones: **not measured**; I would not promise stage 1 on them yet.

## 6. The page
Tried in Firefox with a small page:
- Direction stays per line, from its first letter, as now. English text words inside an Arabic line already come out right.
- **Arabic words in an English line come out in the wrong order**: each word is a box of its own (`inline-block`), so صلاة الجمعة reads backwards.
  Putting a right-to-left mark (U+200F) around each such word fixes it, also for ink pictures.
- A new phrase in a language of the other direction should start a new line. That also hides most direction problems of stage 1.
- Fonts need nothing new: the page's list has Naskh for Arabic and Urdu, and a serif for English.
- Ink: Arabic words can be drawn; English and most Urdu words come back as `ink: null` and stay in the font. A line of both looks untidy; draw ink only
  in lines where every word has it.

## 7. What would change in the app
- `murmurink/speech/setup.py`: fetch `models/tinylid.bin.gz` (3.9 MB, SHA-256 of the unpacked file `fd453584…e64bc`). The library already has its functions.
- `murmurink/speech/tinyasr.py`: a session that keeps the sound of the open phrase, asks tinylid, and starts a second TinyASR session from the phrase's start.
  It needs quick test passes with scores; today's C interface has none, so one small Rust function (about 20 lines) joins `tinyasr.patch`.
  `TinyEngine` keeps only one pack besides Arabic; it must keep the packs in use.
- `settling.py`: words of the open phrase must not settle before the last check (3 s). My first version lost words here when a hold ended late: the
  pause rule must count from the last word, not from now.
- `murmurink/server/dictation.py`: the language becomes a property of each word (`"language"` in the text message) for harakat, fixes and ink, which now go by
  the recording. `web/`: the marks and line rule above.

## Prototype
`~/.cache/khatt-scratch/m2/` (not part of the project): `venv/bin/python code/mixed.py sound.wav [inside]` prints the text live at speaking speed.
`bench2.py` accuracy, `stay.py` staying in one language, `pace.py` delays, `g3.py` and `final_rule.py` the switching rule. No microphone was used.

