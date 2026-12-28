"""Local handwriting recognisers: read a line, and time-align known text to a line."""
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
from safetensors.torch import load_file

from shaping import to_visual

MODELS = Path(__file__).resolve().parents[2] / "models" / "handwriting"
torch.set_num_threads(2)
cv2.setNumThreads(2)


class SmallHTR:
    """rakansuliman/arabic-htr-small (CNN-Transformer-CTC, safetensors)."""

    def __init__(self):
        root = MODELS / "htr-small"
        sys.path.insert(0, str(root))
        from config import Config
        from model import HTRModel
        vocab = json.loads((root / "vocab.json").read_text("utf-8"))
        self.char_to_id = vocab
        self.id_to_char = {v: k for k, v in vocab.items()}
        self.model = HTRModel(Config(**json.loads((root / "config.json").read_text())), len(vocab) + 1)
        self.model.load_state_dict(load_file(str(root / "model.safetensors")))
        self.model.eval()

    @torch.inference_mode()
    def log_probs(self, ink):
        """Return frames x classes and the number of source pixels per frame."""
        h, w = ink.shape
        width = max(384, round(w * 96 / h * 1.5))
        image = cv2.resize(ink.astype(np.float32), (width, 96), interpolation=cv2.INTER_AREA if h > 96 else cv2.INTER_CUBIC)
        padded = np.pad(np.clip(image, 0, 1), ((0, 0), (0, -width % 16)))
        logits, lengths = self.model(torch.from_numpy(padded)[None, None], torch.tensor([width]))
        return logits[0, :int(lengths[0])].log_softmax(-1).numpy(), 4 * w / width

    def read(self, ink):
        ids = self.log_probs(ink)[0].argmax(1)
        return to_visual(self.decode(ids))

    def decode(self, ids):
        kept = [i for i, p in zip(ids, np.r_[-1, ids[:-1]]) if i != p and i != 0]
        return "".join(self.id_to_char[int(i)] for i in kept)

    def align(self, ink, text):
        """Return (start_x, end_x, certainty) for every character, plus mean log-probability.

        Certainty is a log-probability: near 0 is sure, below -3 is a misread."""
        visual = to_visual(text)
        # Characters the model has never seen are aligned as a space.
        ids = [self.char_to_id.get(c, self.char_to_id[" "]) for c in visual]
        logp, scale = self.log_probs(ink)
        spans, path_logp = viterbi(logp, ids)
        score = float(path_logp.mean())
        spans = [(s * scale, (e + 1) * scale, c) for (s, e), c in zip(spans, certainties(logp, ids, spans, path_logp))]
        order = visual_order(text)
        logical = [None] * len(text)
        for visual_pos, logical_pos in enumerate(order):
            logical[logical_pos] = spans[visual_pos]
        return logical, score


class MuharafHTR(SmallHTR):
    """sdkv2/muharaf-arabic-ocr backbone. Used only as an independent judge."""

    def __init__(self):
        sys.path.insert(0, str(MODELS / "muharaf-ctc"))
        from torch_models import CNNTransformerCTC
        # weights_only blocks code execution from the pickle.
        saved = torch.load(MODELS / "muharaf-ctc" / "model.pt", map_location="cpu", weights_only=True)
        config, charset = saved["model_config"], saved["charset"]
        self.charset = charset
        self.model = CNNTransformerCTC(166, config.get("d_model", 256), config.get("transformer_layers", 4),
                                       config.get("transformer_heads", 8), config.get("dim_feedforward", 1024),
                                       0.1, config.get("height_pooling", "attention"))
        self.model.load_state_dict(saved["model_state"])
        self.model.eval()

    @torch.inference_mode()
    def read(self, ink):
        h, w = ink.shape
        image = 1 - cv2.resize(ink.astype(np.float32), (max(8, round(w * 96 / h)), 96), interpolation=cv2.INTER_AREA)
        ids = self.model(torch.from_numpy(image)[None, None])[:, 0].argmax(-1).numpy()
        kept = [int(i) for i, p in zip(ids, np.r_[-1, ids[:-1]]) if i != p and i != 0]
        return "".join(self.charset[i] if isinstance(self.charset, dict) else self.lookup(i) for i in kept)

    def lookup(self, i):
        chars = list(self.charset)
        return chars[i] if len(chars) == 166 else chars[i - 1]


def visual_order(text):
    """Logical index of each visual position."""
    out, i = [], 0
    while i < len(text):
        j = i
        while j < len(text) and text[j].isdigit():
            j += 1
        j = max(j, i + 1)
        out.append(list(range(i, j)))
        i = j
    return [k for run in reversed(out) for k in run]


def viterbi(logp, ids):
    """Best CTC path for known labels: first and last frame of each label, and log-probability per frame."""
    frames, n = len(logp), len(ids)
    states = np.zeros(2 * n + 1, int)
    states[1::2] = ids
    emit = logp[:, states]
    can_skip = np.zeros(len(states), bool)
    can_skip[3::2] = states[3::2] != states[1:-2:2]
    best = np.full(len(states), -np.inf)
    best[:2] = emit[0, :2]
    back = np.zeros((frames, len(states)), np.int8)
    for t in range(1, frames):
        one = np.r_[-np.inf, best[:-1]]
        two = np.where(can_skip, np.r_[-np.inf, -np.inf, best[:-2]], -np.inf)
        options = np.stack([best, one, two])
        back[t] = options.argmax(0)
        best = options.max(0) + emit[t]
    s = len(states) - 1 if best[-1] > best[-2] else len(states) - 2
    path = np.zeros(frames, int)
    for t in range(frames - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    spans = []
    for k in range(n):
        hits = np.flatnonzero(path == 2 * k + 1)
        spans.append((int(hits[0]), int(hits[-1])) if len(hits) else (0, 0))
    return spans, emit[np.arange(frames), path]


def certainties(logp, ids, spans, path_logp):
    """How well each character was read, counting unexpected extra ink around it.

    Looking only at the character's own frames would accept a piece that still carries a bit of
    its old neighbour. There the recogniser wants an extra letter, which makes the path unlikely.
    """
    middles = [(s + e) // 2 for s, e in spans]
    edges = [0] + [(a + b) // 2 for a, b in zip(middles, middles[1:])] + [len(logp) - 1]
    result = []
    for k, (start, end) in enumerate(spans):
        own = float(logp[start:end + 1, ids[k]].max())
        # Letter borders are naturally a little unsure, hence the allowance of 1.
        around = float(path_logp[edges[k]:edges[k + 1] + 1].min()) + 1.0
        result.append(min(own, around, 0.0))
    return result


def edit_distance(a, b):
    row = np.arange(len(b) + 1)
    for i, ca in enumerate(a, 1):
        previous, row = row, np.r_[i, np.zeros(len(b), int)]
        for j, cb in enumerate(b, 1):
            row[j] = min(previous[j] + 1, row[j - 1] + 1, previous[j - 1] + (ca != cb))
    return int(row[-1])


def break_into_lines(reader, line_inks, text):
    """Split a whole passage over the written lines, so nobody has to type line breaks.

    Lines are read right to left, which puts their frames in the same order as the text.
    One alignment over all lines then shows where each line ends.
    """
    parts = [reader.log_probs(ink)[0][::-1] for ink in line_inks]
    ends = np.cumsum([len(p) for p in parts])
    words = text.split()
    # Digits run left to right on paper, so they are flipped to match the reversed frames.
    flat = " ".join(w[::-1] if w.isdigit() else w for w in words)
    ids = [reader.char_to_id.get(c, reader.char_to_id[" "]) for c in flat]
    spans, _ = viterbi(np.concatenate(parts), ids)
    lines, position = [[] for _ in parts], 0
    for word in words:
        middles = [np.mean(spans[position + k]) for k in range(len(word))]
        lines[min(int(np.searchsorted(ends, np.median(middles), "right")), len(parts) - 1)].append(word)
        position += len(word) + 1
    return [" ".join(l) for l in lines]
