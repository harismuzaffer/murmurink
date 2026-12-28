# Test data: sources and licences

Every item's own source, licence and transcript is in `speech/manifest.jsonl`, `speech/languages.jsonl` (English and Urdu)
or `handwriting/manifest.jsonl`.
This data is for testing on this machine. Do not ship it inside the app: several sources forbid commercial use.

| Source | Used for | Licence |
|---|---|---|
| [FLEURS](https://huggingface.co/datasets/google/fleurs), `ar_eg` test | 18 speech clips | CC BY 4.0 |
| [FLEURS](https://huggingface.co/datasets/google/fleurs), `en_us` and `ur_pk` test | 4 English and 5 Urdu speech clips | CC BY 4.0 |
| [Common Voice 17](https://huggingface.co/datasets/fixie-ai/common_voice_17_0), Arabic test (re-upload by fixie-ai) | 22 speech clips | CC0 1.0 |
| [SADA 2022](https://huggingface.co/datasets/MohamedRashad/SADA22) test (re-upload) | 17 dialect clips | CC BY-NC-SA 4.0 |
| [SAQR](https://zenodo.org/records/21800019) (Kasem et al., 2026) | 8 modern writers, printed sample | CC BY 4.0 |
| [Muharaf-public](https://zenodo.org/records/11492215) (Saeed et al., 2024), via a [page-level re-upload](https://huggingface.co/datasets/TheRealOKAI/muharaf-public-pages) | 7 archive writers | CC BY-NC-SA. The re-upload says MIT; we follow the authors' terms |
| scikit-image `astronaut.png` (NASA) | non-handwriting photo | public domain |

Changes made: speech was converted to 16 kHz mono WAV and mixed, attenuated or joined for the derived clips.
Handwriting pages were cropped, turned upright, shrunk to 2400 px, or reassembled from line crops.
