# Speech on the user's own device: what else makes it cheaper (ticket P1)

**The surest big gain is an installed app that runs the same engine as a normal program: the words stay the same, one reading should take
about half the time (published for other devices, not measured on the user's phone).** The graphics chip is a gamble: on this laptop
it was 2.8 times as fast at best and slower at worst, depending on the pauses. WebNN and other browser features give nothing today. No
separate streaming model exists that beats the one TinyASR already contains.
Two tests decide it on the phone itself, before anything is built: see "Run on the phone".

## Ranking
| | Option | Expected gain | Accuracy | Cost | Certainty |
|---|---|---|---|---|---|
| 1 | TinyASR's own streaming pass for the first words, a reading only per phrase (agent D1) | the largest: far fewer readings | D1's early figures: nearly the same | small | D1 measures it; not repeated here |
| 2 | Installed app, same engine and page | one reading 1.7 to 2 times as fast; perhaps more on chips with i8mm | same model; rounding between kernels not compared | medium, then yearly upkeep | published on Apple chips; phone not measured |
| 3 | Encoder on the graphics chip (WebGPU) | from none to about 2 times, only for the multiplications | same arithmetic possible | high: the whole encoder must be rewritten | open until the page has run on the phone |
| 4 | Faster start (7.7 s on the user's phone) | seconds, once per visit; readings unchanged | none lost | small | cause not measured |
| 5 | WebNN, memory64, thread priorities, performance hints in the browser | none today | - | - | documented |

## 1. WebGPU
**What would go there:** the whole encoder, not the multiplication alone. One reading of 6.8 s has 217 int4 products (4.8 billion multiply-adds, 54
million weights; from the shapes in the Arabic pack), each needing the result of the one before. A trip to the chip and back costs about 4 ms
in Chromium (100 ms in Firefox), so one trip per product takes 0.9 s. In one go, the trip is paid once.
Attention, convolutions and the front end would have to be written for the chip too; the search for words stays on the processor.

**Trial:** all 217 products at their real sizes, made-up weights, against TinyASR's own WebAssembly kernel. Results checked against plain
JavaScript: equal to 1e-7 with 8-bit inputs, to 0.0012 with 16-bit fractions. Laptop on battery, Radeon of the Ryzen 4750U, other agents working. Chromium needed test switches to use this chip.

| Median, ms | Processor | Chip, without pauses | Chip, in turns with the processor | Load |
|---|---|---|---|---|
| Chromium 158, 4 threads | 265 | 109 | 203 | 19 to 20 |
| Chromium 158, 2 threads, three runs | 173 / 261 / 266 | 79 / 93 / 95 | 201 / 202 / 202 | 8 to 11 |
| Firefox 162, 4 threads | 191 | 200 | 230 | 12 to 15 |

- **The chip is slower after a pause** (probably its clock drops). Live dictation has pauses, so "in turns" is the honest column: 0.8 to 1.3 times as fast.
- One minute without a break: chip 105 ms at first, 106 at the end; processor (2 threads) 300 and 205, because the load changed. Says nothing about a phone.
- The chip column leaves out everything but the products. The whole encoder will take longer.
- My shader is a first version. A tuned one may be faster; phone chips have other strengths.
- A fault worth knowing: a WGSL array declared inside a loop was not reset to zero on this chip, and results were wrong until I set it by hand.
- **Heat:** I found no measurement of WebGPU against WebAssembly on phones. One [report](https://github.com/decitre/lmlite/issues/175) has WebGPU 1.5 to 1.8 times slower on a Galaxy S20 FE.

**Support** ([gpuweb status](https://github.com/gpuweb/gpuweb/wiki/Implementation-Status), read 29 December 2026): Chrome on Android 12+ with ARM or Qualcomm chips since 121,
Imagination on Android 16+ since 139, Samsung Xclipse not yet; Chrome on Windows and Mac 113, on Linux only newer Intel (144) and NVIDIA (147);
Safari 26 on Mac and iPhone; Firefox on Windows 141 and Mac 145 to 147, but on Android behind a flag. WebAssembly must stay for the others.

## 2. WebNN and other browser features
- **WebNN:** behind a flag. Chrome's public trial is "tentatively targeted for version 160" ([W3C, October 2026](https://www.w3.org/2026/10/26-webmachinelearning-minutes.html)), and
  [Android was left out of it](https://mid.mail-archive.com/blink-dev@chromium.org/msg15857.html) in February "due to the implementation's immaturity". On Android the [documentation](https://webnn.io/en/api-reference/browser-compatibility/api) lists no NPU. Not usable.
- **Relaxed SIMD:** already used, and good on ARM: V8 turns it into the `sdot` instruction where the chip has it
  ([source](https://github.com/v8/v8/blob/main/src/compiler/backend/arm64/code-generator-arm64.cc)). The faster `smmla` (i8mm) is not among V8's ARM features, and no WebAssembly instruction asks for it.
- **Coming:** 16-bit fractions in SIMD are in phase 2, wider vectors in phase 1 ([proposals](https://github.com/WebAssembly/proposals)). Nothing to plan with yet.
- **memory64:** slower, only for more than 4 GB ([SpiderMonkey](https://spidermonkey.dev/blog/2025/01/15/is-memory64-actually-worth-using.html)). We use about 100 MB.
- **Big and little cores:** a page can neither choose cores nor set priorities. Chrome's rule that would keep ordinary threads off the biggest cores is
  [off by default](https://chromium.googlesource.com/chromium/src/+/HEAD/base/threading/platform_thread_android.cc). The only lever is the number of threads (D1).
- **Heat signals:** Compute Pressure is not on Android ([Chrome](https://groups.google.com/a/chromium.org/g/blink-dev/c/7leKysvPZWk)). The page must judge by its own reading times.

## 3. An installed app
**Gain, published:** TinyASR on an Apple M5 Pro with 4 threads: about 155 times real time as a program, 90 in Chrome (its README, 1.7 times);
its Hugging Face card says 120 and 60 (2 times). Both use `sdot` there. Android chips with i8mm get more: one `smmla` does the work of two `sdot`. In
[IREE's int8 x int4 test](https://opensecura.googlesource.com/3p/openxla/iree/+/92fe572d286c77b12d589ef5cd46dfa3e84bbed5) that gave 1.06 to 1.45 times for 2 to 8 rows (device not named).
**Measured here:** the same products, 2 threads: 56 to 61 ms as a program, 173 ms in Chromium, load 8 to 10. A whole reading as a program: 130 to 149 ms.
This laptop has 256-bit instructions that WebAssembly lacks, so an ARM phone will gain less than this.
**Checked:** the engine builds for 64-bit ARM without changes to its kernels, and the program contains 144 `smmla` and 337 `sdot`. It has not run on a phone.
An old phone without either ([Snapdragon 680](https://github.com/dkaraush/tinyasr/issues/38)) still reaches about 10 times real time with 4 threads on whole files.

- **The page can stay the same.** `BrowserEngine.connect()` already behaves like the server's WebSocket; the app gives it a third version that calls Rust.
  Tauri's Android part asks for the microphone ([source](https://github.com/tauri-apps/wry/blob/dev/src/android/kotlin/RustWebChromeClient.kt)). I built no app.
- **What only an app can do:** tell Android which threads matter and how long a reading may take
  ([hint API](https://source.android.com/docs/core/perf/performance-hint-api), Android 12+), read the thermal state, keep its files for good.
- **Tauri or a small Android shell:** Tauri also gives desktop apps from one code base, but is a large dependency. For Android alone a WebView with about
  one screen of Kotlin is less to maintain. My advice: Android shell first, Tauri only if desktop apps are wanted.
- **Upkeep:** Google Play wants a recent target version every year ([rule](https://support.google.com/googleplay/android-developer/answer/11926878?hl=en)). iPhone needs a Mac and a paid account; Safari stays the way there.
- **Without the store:** from 2027 Android wants developers registered for all apps, also outside Play. A free account covers
  [up to 50 devices](https://support.google.com/android-developer-console/answer/16561738?hl=en), a full one costs $25. Installing by cable stays possible.
- **Licence:** giving out the app is conveying, so the app's source must be offered under the GPL. New on 28 December 2026: TinyASR
  [allows app stores](https://github.com/dkaraush/tinyasr/commit/8bdecc4) explicitly, if the source is public. That commit changes only licence texts, so our pinned version can move to it without new tests of
  the recogniser. Requests for closed apps were refused ("no exceptions made", issue 38). For the page and server: the lawyer's questions in `docs/tickets/D1.md` remain.

## 4. A separate streaming model for the first words
It would have to beat TinyASR's own streaming pass, which costs no download. D1's early figures for that pass alone, 12 to 14 FLEURS clips per language: 4.7% (Arabic), 11.2%
(English), 14.5% (Urdu) word errors at about 0.08 s of work per second. I stopped my own run of this so as not to repeat it.

| Model | Languages of ours | Size | Licence | FLEURS word errors (publisher) |
|---|---|---|---|---|
| [Urdu Streaming Zipformer](https://github.com/mwzkhalil/Urdu-Streaming-ASR) | Urdu | about 20M | code Apache-2.0; weights: own terms | 28% |
| [VoxNexus](https://arxiv.org/abs/2612.14803), December 2026 | English | 24M | not checked | 9.0% on other sets; steps of 0.96 s, too slow for us |
| [Moonshine streaming tiny](https://huggingface.co/moonshine-ai/moonshine-streaming-tiny-ar) | Arabic | 27M | MIT | 12.6% (we measured 16%) |
| [Nemotron 3.5](https://huggingface.co/nvidia/nemotron-3.5-asr-streaming-0.6b) | Arabic, English | 600M | OpenMDW-1.1 | Arabic 12.1 to 13.2%; no Urdu |
| [Audar Flash](https://huggingface.co/audarai/Audar-ASR-V1-Flash) | Arabic, English | 780M | own | not given; 32% average on dialect sets |

None covers all three, and none is better. **Do not add a second model.**

## 5. Also found
- **Start:** 7.7 s on the user's phone, against 0.3 s for loading the model as a program here. Two likely causes, not measured: the page arranges all
  weights anew at every start, and Chrome [keeps translated programs](https://v8.dev/blog/wasm-code-caching) only with `compileStreaming`, which our downloaded parts do not use. Fix: store the weights arranged, and serve the program as a normal `.wasm` file.
- **Waiting threads:** TinyASR's source reports 14 to 17% fewer cycles on a Snapdragon 8 Elite with 2 threads pinned to its 2 fastest cores and shorter busy waiting. Pinning needs an app.

## Run on the phone
Everything is in `~/.cache/khatt-scratch/p1speed/`. Neither test has run on a phone yet.
1. **Graphics chip:** `python3 serve.py --https`, then on the phone, in the same Wi-Fi, `https://<address of the laptop>:8791/`, and accept the warning about the certificate. With a cable instead:
   `python3 serve.py` and `adb reverse tcp:8791 tcp:8791`, then `http://localhost:8791/`. Press "Test this device", then once more with "Longer test", and copy the numbers.
2. **Normal program:** cable, USB debugging, then `./phone-native.sh`. It installs nothing and deletes its files. Compare "reading", 3 threads, with the 0.16 s (cool) and 0.27 s (warm) of the browser.

**How to decide:** program at most 0.10 s with 3 threads: build the Android shell. Chip at least 2 times as fast *in turns*, and steady for the minute: try the whole encoder there. Otherwise neither; D1's fewer readings are then the way.
Rebuild with `build-native.sh` and `build-web.sh`. The thresholds are my judgement.
