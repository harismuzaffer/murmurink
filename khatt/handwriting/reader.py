"""The local handwriting reader. It tells where each letter of a known text is, and how readable it is.

Only learning uses it. The weights are rakansuliman/arabic-htr-small; the network is written here again,
so that no downloaded code runs.
"""
import json
import math
import os
from pathlib import Path

# Torch keeps prepared code for every picture width it meets. Lines have hundreds of widths, and on
# processors with AVX-512 that grew by over 1 GB while learning one page. Read when torch loads.
os.environ.setdefault("ONEDNN_PRIMITIVE_CACHE_CAPACITY", "16")

import cv2
import numpy as np
import torch
from safetensors.torch import load_file
from torch import nn

from khatt.handwriting.cutting import Found
from khatt.handwriting.letters import order_on_paper

MODEL_FOLDER = Path(__file__).resolve().parents[2] / "models" / "handwriting" / "htr-small"
HEIGHT = 96
STRETCH = 1.5  # the model was trained on lines widened by this much
MIN_WIDTH = 384
THREADS = min(4, os.cpu_count() or 1)  # more threads than processors made learning several times slower
WIDTH, LAYERS, HEADS = 512, 6, 8


class Network(nn.Module):
    """Convolutions, then a transformer; one row of letter scores per four picture columns."""

    def __init__(self, classes: int):
        super().__init__()
        self.cnn = nn.Sequential(stage(1, 32, (2, 2)), stage(32, 64, (2, 2)),
                                 stage(64, 128, (2, 1)), stage(128, 256, (2, 1)))
        self.projection = nn.Linear(256, WIDTH)
        self.input_norm = nn.LayerNorm(WIDTH)
        layer = nn.TransformerEncoderLayer(WIDTH, HEADS, 4 * WIDTH, 0.0, "gelu", batch_first=True, norm_first=True)
        self.encoder = nn.TransformerEncoder(layer, LAYERS, nn.LayerNorm(WIDTH), enable_nested_tensor=False)
        self.classifier = nn.Linear(WIDTH, classes)

    def forward(self, pictures, widths):
        """`widths` are the columns that hold writing; the rest of each picture is padding."""
        sequence = self.cnn(pictures).mean(2).transpose(1, 2)
        sequence = self.input_norm(self.projection(sequence))
        steps = torch.arange(sequence.shape[1])
        frequencies = torch.exp(torch.arange(0, WIDTH, 2) * (-math.log(10000.0) / WIDTH))
        angles = steps[:, None] * frequencies[None]
        sequence = sequence + torch.stack((angles.sin(), angles.cos()), -1).flatten(1)
        padding = steps[None] >= ((widths + 3) // 4)[:, None]
        return self.classifier(self.encoder(sequence, src_key_padding_mask=padding))


def stage(inputs: int, outputs: int, stride: tuple[int, int]) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(inputs, outputs, 3, stride, 1, bias=False), nn.BatchNorm2d(outputs), nn.GELU(),
        nn.Conv2d(outputs, outputs, 3, 1, 1, bias=False), nn.BatchNorm2d(outputs), nn.GELU())


class Reader:
    """Reads ink pictures: height x width arrays, 0 for paper and 1 for ink."""

    def __init__(self, folder: Path = MODEL_FOLDER):
        if not (folder / "model.safetensors").exists():
            raise FileNotFoundError(f"The handwriting reader is missing in {folder}. "
                                    "Run once: uv run python -m khatt.handwriting.download")
        torch.set_num_threads(THREADS)
        cv2.setNumThreads(1)  # its own pool of one thread per core would compete with torch
        self.ids = json.loads((folder / "vocab.json").read_text("utf-8"))
        self.letters = {number: letter for letter, number in self.ids.items()}
        self.network = Network(len(self.ids) + 1)
        self.network.load_state_dict(load_file(str(folder / "model.safetensors")))
        self.network.eval()

    @torch.inference_mode()
    def scores(self, inks: list[np.ndarray]) -> list[tuple[np.ndarray, float]]:
        """For each picture: log-probabilities (steps x characters) and picture columns per step."""
        pictures = [scale_line(ink) for ink in inks]
        widths = [p.shape[1] for p in pictures]
        batch = np.zeros((len(pictures), 1, HEIGHT, -(-max(widths) // 16) * 16), np.float32)
        for row, picture in zip(batch, pictures):
            row[0, :, :picture.shape[1]] = picture
        logits = self.network(torch.from_numpy(batch), torch.tensor(widths)).log_softmax(-1).numpy()
        return [(row[:(w + 3) // 4], 4 * ink.shape[1] / w) for row, w, ink in zip(logits, widths, inks)]

    def read(self, scores: np.ndarray) -> str:
        """The most likely text, without knowing what it should be."""
        best = scores.argmax(1)
        fresh = np.r_[True, best[1:] != best[:-1]]
        return "".join(self.letters.get(number, "") for number in best[fresh].tolist())

    def characters(self, text: str) -> list[int]:
        """Model ids; a character the model does not know counts as a space."""
        return [self.ids.get(c, self.ids[" "]) for c in text]

    def find(self, inks: list[np.ndarray], texts: list[str]) -> list[list[Found]]:
        """Find every character of each known text in its picture."""
        results = []
        for (logp, step), text in zip(self.scores(inks), texts):
            order = order_in_line(text)[::-1]  # the picture runs left to right
            ids = self.characters("".join(text[i] for i in order))
            spans, path = best_path(logp, ids)
            found = [None] * len(text)
            for place, (start, end), sure in zip(order, spans, certainties(logp, ids, spans, path)):
                found[place] = Found(start * step, (end + 1) * step, sure)
            results.append(found)
        return results


def scale_line(ink: np.ndarray) -> np.ndarray:
    """Bring a line to the height and stretch the model was trained on."""
    height, width = ink.shape
    size = (max(MIN_WIDTH, round(width * HEIGHT / height * STRETCH)), HEIGHT)
    how = cv2.INTER_AREA if height > HEIGHT else cv2.INTER_CUBIC
    return np.clip(cv2.resize(ink.astype(np.float32), size, interpolation=how), 0, 1)


def order_in_line(text: str) -> list[int]:
    """Position in the text of each character, from the right edge of the line to the left."""
    order, start = [], 0
    for word in text.split(" "):
        order += [start + i for i in order_on_paper(word)]
        start += len(word)
        if start < len(text):
            order.append(start)  # the space
        start += 1
    return order


def best_path(logp: np.ndarray, ids: list[int]) -> tuple[list[tuple[int, int]], np.ndarray]:
    """Most likely way to read `ids` (CTC): first and last step of each, and log-probability per step."""
    steps, n = len(logp), len(ids)
    states = np.zeros(2 * n + 1, int)  # a blank before, between and after the characters
    states[1::2] = ids
    emit = logp[:, states]
    # The blank between two equal characters cannot be skipped.
    can_skip = np.zeros(len(states), bool)
    can_skip[3::2] = states[3::2] != states[1:-2:2]
    best = np.full(len(states), -np.inf)
    best[:2] = emit[0, :2]
    back = np.zeros((steps, len(states)), np.int8)
    for t in range(1, steps):
        one = np.r_[-np.inf, best[:-1]]
        two = np.where(can_skip, np.r_[-np.inf, -np.inf, best[:-2]], -np.inf)
        options = np.stack([best, one, two])
        back[t] = options.argmax(0)
        best = options.max(0) + emit[t]
    state = len(states) - 1 if best[-1] > best[-2] else len(states) - 2
    path = np.zeros(steps, int)
    for t in range(steps - 1, -1, -1):
        path[t] = state
        state -= int(back[t, state])
    spans = []
    for k in range(n):
        hits = np.flatnonzero(path == 2 * k + 1)
        spans.append((int(hits[0]), int(hits[-1])) if len(hits) else (0, 0))
    return spans, emit[np.arange(steps), path]


def certainties(logp, ids, spans, path) -> list[float]:
    """How well each character was read, counting unexpected extra ink around it.

    Its own steps alone would accept a piece that still carries a bit of its old neighbour. There the
    reader wants an extra letter, which makes the path unlikely.
    """
    middles = [(s + e) // 2 for s, e in spans]
    edges = [0] + [(a + b) // 2 for a, b in zip(middles, middles[1:])] + [len(logp) - 1]
    result = []
    for k, (start, end) in enumerate(spans):
        own = float(logp[start:end + 1, ids[k]].max())
        # Borders between letters are naturally a little unsure, hence the allowance of 1.
        low, high = min(edges[k], edges[k + 1]), max(edges[k], edges[k + 1])
        around = float(path[low:high + 1].min()) + 1.0
        result.append(max(-20.0, min(own, around, 0.0)))
    return result
