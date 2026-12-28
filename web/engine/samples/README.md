# Recordings for the check on web/browser-test.html

From [FLEURS](https://huggingface.co/datasets/google/fleurs), development split (Google, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
Nothing here is from `testdata/`.

- `ar.wav`: the first 36.4 s of `tests/browser/clips/natural.wav`, three sentences of `ar_eg` joined.
- `en.wav`: `en_us` 10305808618795196942, 10461636001046553742, 11909868287041540501 and 10486393012874569877, joined and
  brought to one loudness.
- `*.json`: each word and the second at which it ends. Arabic: found by Whisper large-v3-turbo. English: found by TinyASR itself
  on the laptop, plus 0.06 s, which is the median difference from Whisper on the Arabic recording. Not checked by ear, so a
  delay measured with them is good to about 0.1 s.
