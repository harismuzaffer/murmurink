# Live Arabic speech recognition (ticket R1)

**Use TinyASR (Arabic pack) with shorter, more frequent re-decoding, and let only the last word wait 140 ms.**
Final code on a quiet laptop, three clips without pauses that were not used in this study: a word is on screen 97 ms
(median) and 355 ms (95th percentile) after it is spoken, with 9.2% word errors. The user found this model.
Final numbers, and behaviour on a busy laptop, are in `docs/tickets/B1.md`; the tables below are how it was chosen.

- Code and weights: [GitHub](https://github.com/dkaraush/tinyasr) commit `39021c5`, [Hugging Face](https://huggingface.co/TelegramMessenger/TinyASR).
  No account needed. Installed in `models/speech/tinyasr/` (50 MB) by `uv run python -m murmurink.speech.setup`.
- **Licence: GPL-3.0-or-later, code and weights.** Private use is free. Anyone who passes the app on must offer
  the app's source under the GPL too.
- Checked before building: no build script, no dependencies, no network or process calls. The Arabic pack is identical on both sites.

## Measured on this laptop

Machine: Ryzen 7 PRO 4750U, 4 threads, mains power. Other project work was running, about 1.3 to 2 cores during the
timings below. Clips are real human speech.

### Delay, 3 clips of 60 s without pauses (about 365 words), 20 ms microphone chunks

"On screen" is when the correct whole word first shows. "Changes" are shown words that later changed, per 100 words.

| Setup | On screen, median / p95 | Stays right from, median / p95 | Changes | Word errors | Final text after stop, p95 |
|---|---|---|---|---|---|
| **TinyASR, 120 ms refresh, 140 ms hold** (replayed from the run below) | **140 / 400 ms** | 140 / 400 ms | 17 | 4.9% | 338 ms |
| TinyASR, 120 ms refresh, no hold | -30 / 229 ms | -14 / 294 ms | 153 | 4.9% | 338 ms |
| TinyASR, 160 ms refresh, no hold | -4 / 256 ms | 15 / 354 ms | 117 | 4.6% | 316 ms |
| Nemotron 160 ms, our faster build | 400 / 552 ms | 409 / 552 ms | 0 | 13.7% | 899 ms |
| Nemotron 320 ms, our faster build | 472 / 663 ms | 476 / 663 ms | 0 | 10.8% | 422 ms |
| Nemotron 320 ms, as published | 503 / 712 ms | 509 / 712 ms | 0 | 12.1% | 544 ms |

Negative delay means the model guessed the word before it was finished. Such guesses cause most of the changes.
On 8 separate FLEURS clips (194 words) the chosen setup gives 140 / 380 ms, 30 changes per 100 words, 9.4% errors.

The hold is the trade-off knob (same 3 clips):

| Hold | 0 | 60 | 100 | 120 | **140** | 160 | 200 ms |
|---|---|---|---|---|---|---|---|
| On screen p95, ms | 229 | 320 | 360 | 380 | **400** | 420 | 460 |
| Changes per 100 words | 153 | 150 | 98 | 33 | **17** | 16 | 16 |

One-clip results only: TinyASR as published 238 / 667 ms; Nemotron 560 ms 731 / 1051 ms and the 8-language zipformer
598 / 781 ms (both with 100 ms chunks and 5 to 8 other cores busy).

### Accuracy (word error rate, %)

Folded means أ إ آ count as ا, ى as ي, ة as ه. Strict does not fold them. Both ignore tashkeel, tatweel, punctuation
and digit style. Numbers written as words instead of digits count as errors.

| Model | FLEURS, 40 clips: folded / strict | Common Voice 17, 100 clips: folded / strict | Real-time factor | Added memory |
|---|---|---|---|---|
| **TinyASR, live, chosen settings** | 9.6 / 10.0 | 5.6 / 7.5 | about 0.58 | about 100 MB |
| TinyASR, second pass on the whole clip | 8.6 / 9.0 | 5.5 / 7.3 | 0.03 | about 130 MB |
| NVIDIA FastConformer Arabic (needs the whole clip) | 13.3 / 13.9 | 9.6 / 11.3 | 0.03 | 460 MB |
| Nemotron 320 ms live + FastConformer correcting each phrase | 12.4 / 12.9 | not tested | 0.57 | 1270 MB |
| Nemotron 3.5 streaming, 560 ms | 15.4 / 15.9 | 18.6 / 19.9 | 0.26 | 1000 MB |
| Nemotron 3.5 streaming, 320 ms | 16.0 / 16.7 | 21.4 / 22.6 | 0.42 | 1000 MB |
| Moonshine streaming tiny (whole clip) | 16.0 / 16.4 | 21.4 / 22.4 | 0.03 | 390 MB |
| Nawah 60M (whole clip) | 16.4 / 18.1 | 21.2 / 23.3 | 0.01 | 410 MB |
| 8-language streaming zipformer | 21.3 / 21.6 | 38.3 / 39.7 | 0.16 | 470 MB |

One FLEURS clip has broken audio and is wrong for every model checked; it adds 1 to 2 points to each FLEURS figure.

### Silence and noise

15 s each of digital silence, pink noise at -60, -40 and -25 dB, white noise, mains hum, key clicks, and a music chord:
TinyASR wrote **nothing**, live or second pass. Twelve voices talking at once at -40 dB made it write a short false sentence.
Those are real voices, so a voice detector cannot reject them. A loudness threshold did not help (B1).

### How good are these numbers?

- Word end times come from Whisper turbo. Against 18 real pauses its error was -10 ms (median), -68 to +73 ms (5th to 95th percentile).
- The settings and the hold were chosen on these same clips, so these delays and errors are flattering. B1 repeats them on
  FLEURS *dev* clips that were not used here: word errors are 9.2% there, not 4.9%.
- The no-pause clips are FLEURS recordings joined with gaps over 120 ms removed. No single person speaks for 60 s.
- One of the 40 FLEURS accuracy clips is also in `testdata/`. None of the clips used for timing are.
- The publisher says training was "primarily" on YODAS v3 (YouTube) and does not list the rest, so FLEURS or Common
  Voice may be partly in its training data. FastConformer and Nemotron list both as training sources.

## Publisher claims (not measured by us)

- TinyASR: 5.0% on Arabic FLEURS, 6.2% on Common Voice 17, for the second pass. We measured 8.6% and 5.5% on smaller samples.
- FastConformer: 8.18% FLEURS, 10.20% Common Voice. Moonshine: 12.56% FLEURS, 17.86% Common Voice (400-clip sample).

## How it works, and what we changed

TinyASR runs a streaming pass in 320 ms steps, and re-reads the open sentence with full context every few hundred
milliseconds. The re-reading gives the accuracy. Published settings re-read up to 20 s, then wait twice as long as that took.
`murmurink/speech/tinyasr.patch` changes five values: refresh 320 -> 120 ms, wait 2.0 -> 0.5 times the last re-read,
live limit 20 -> 5 s, left context 4 -> 2 s, and greedy search for live re-reads.
It also skips re-reads while catching up; without that, these values fall behind for good on a busy CPU (see B1).

## Rejected

| Option | Why |
|---|---|
| Nemotron 3.5 streaming 0.6B (OpenMDW-1.1) | Over 400 ms median, more errors. The published 80 ms version needs 109 ms per step, so it cannot keep up. We halved the single-thread work of the 160 ms version (`speedup_encoder.py`); then memory speed (about 12 GB/s, 600 MB read per step) is the limit |
| FastConformer Arabic re-run on the growing clip (CC-BY-4.0) | Fell 196 s behind in a 60 s clip. With a sliding 12 s window: 850 / 3022 ms |
| Moonshine streaming tiny (MIT) | Our incremental version: 19.7% errors on FLEURS and real-time factor 0.69 on a busy machine |
| 8-language zipformer (Apache-2.0 on a re-upload; original not checked) | Highest error rate |
| faster-whisper turbo | Not scored. Aligning 411 s of audio took over 7 minutes with 8 threads, slower than real time |
| faster-whisper small, Vosk mgb2 (Apache-2.0) | Downloaded, not tested |
| Voxtral Realtime 4B, Audar ASR, Cohere Transcribe Arabic, Qwen3-ASR | Not tested. 4B parameters is too large for this memory speed; Audar has its own licence; Cohere needs an account; none is a small streaming model |

## Minimal streaming snippet

```python
from murmurink.speech.tinyasr import TinyEngine

session = TinyEngine().open()
for chunk in microphone():            # float32, 16 kHz, 20 ms each
    transcript = session.feed(chunk)  # None when no word changed
    if transcript:
        print(" ".join(transcript.settled + transcript.newest))
print(" ".join(session.finish().settled))
```

## Dialect
Egyptian (60 Casablanca clips), live: 29.9% word errors with the `ar` setting, 28.9% with `ar-EG`. Other dialects: not tested.

## Sources
[TinyASR card](https://huggingface.co/TelegramMessenger/TinyASR) ·
[Nemotron 3.5](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b) and its [licence](https://openmdw.ai/license/1-1/) ·
[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) ·
[FastConformer Arabic](https://huggingface.co/nvidia/stt_ar_fastconformer_hybrid_large_pc_v1.0), [ONNX copy used](https://huggingface.co/vladadu/stt-ar-fastconformer-sherpa-onnx) ·
[Moonshine streaming tiny Arabic](https://huggingface.co/moonshine-ai/moonshine-streaming-tiny-ar), [ONNX copy used](https://huggingface.co/Masterx/moonshine-streaming-tiny-ar-ONNX) ·
[Nawah](https://huggingface.co/oddadmix/Nawah-ASR-60M-Max-Arabic-ONNX) ·
[8-language zipformer](https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-ar_en_id_ja_ru_th_vi_zh-2025-02-10) ·
[Vosk models](https://alphacephei.com/vosk/models) ·
[FLEURS](https://huggingface.co/datasets/google/fleurs) ·
[Common Voice 17 copy](https://huggingface.co/datasets/fixie-ai/common_voice_17_0) ·
[Casablanca](https://huggingface.co/datasets/UBC-NLP/Casablanca) (CC-BY-NC-ND, internal testing only)
