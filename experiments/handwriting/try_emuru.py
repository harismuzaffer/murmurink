"""Zero-shot check of Emuru (CVPR 2025): Arabic text, Arabic style line, CPU time.

The model code in models/handwriting/emuru was read before use. It is loaded from disk, not by remote code.
"""
import importlib
import sys
import time

import cv2
import numpy as np
import torch
from safetensors.torch import load_file

import page
from khatt_data import load
from recogniser import MODELS

torch.set_num_threads(2)
sys.path.insert(0, str(MODELS))
emuru = importlib.import_module("emuru.modeling_emuru")
config = emuru.EmuruConfig(vae_name_or_path=str(MODELS / "emuru_vae"))
model = emuru.Emuru(config)
missing = model.load_state_dict(load_file(str(MODELS / "emuru" / "model.safetensors")), strict=False)
print("missing", missing.missing_keys[:5], "unexpected", missing.unexpected_keys[:5])
model.eval()

image, text = load(484, 1)
ink, _ = page.ink_map(image)
line = page.crop(page.split_lines(page.deskew(ink), len(text))[1])[0]
line = cv2.resize(line.astype(np.float32), (int(line.shape[1] * 64 / line.shape[0]) // 8 * 8, 64), interpolation=cv2.INTER_AREA)
style = torch.from_numpy(1 - 2 * line)[None].repeat(3, 1, 1)
rows = [np.uint8((1 - line) * 255)]
for words in ("سافر أحمد", "travelled home"):
    torch.manual_seed(0)
    start = time.time()
    out = np.array(model.generate(style_text=text[1], gen_text=words, style_img=style, max_new_tokens=48).convert("L"))
    print(words, out.shape, f"{time.time() - start:.1f}s")
    rows.append(out)
width = max(r.shape[1] for r in rows)
cv2.imwrite(sys.argv[1], np.vstack([cv2.copyMakeBorder(r, 8, 8, 0, width - r.shape[1], cv2.BORDER_CONSTANT, value=255) for r in rows]))
