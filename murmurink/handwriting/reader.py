"""The local handwriting reader. It tells where each letter of a known text is, and how readable it is.

Only learning uses it. The weights are rakansuliman/arabic-htr-small; `convert.py` turns them into the file read here.
"""
import json
import os
from pathlib import Path

import cv2
import numpy as np
import onnxruntime

from murmurink.handwriting.cutting import Found
from murmurink.handwriting.letters import order_on_paper

MODEL_FOLDER = Path(__file__).resolve().parents[2] / "models" / "handwriting" / "htr-small"
MODEL_FILE = "reader.onnx"
HEIGHT = 96
STRETCH = 1.5  # the model was trained on lines widened by this much
MIN_WIDTH = 384
# Width of a line by its height. Of 2,390 written lines 99% are below 28. A flatter strip, such as the edge of a page,
# would become so wide at the height above that reading it took 600 MB.
FLATTEST = 28
THREADS = min(4, os.cpu_count() or 1)  # more threads than processors made learning several times slower


class Reader:
    """Reads ink pictures: height x width arrays, 0 for paper and 1 for ink."""

    height = HEIGHT  # of the pictures that the network takes

    def __init__(self, folder: Path = MODEL_FOLDER):
        if not (folder / MODEL_FILE).exists():
            raise FileNotFoundError(f"The handwriting reader is missing in {folder}. "
                                    "Run once: uv run python -m murmurink.handwriting.download")
        cv2.setNumThreads(1)  # its own pool of one thread per core would compete with the reader's
        self.ids = json.loads((folder / "vocab.json").read_text("utf-8"))
        self.letters = {number: letter for letter, number in self.ids.items()}
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        options.enable_mem_pattern = False  # a plan of the memory for each width; nearly every line has its own
        # Threads that wait for the next line would keep the processor busy while speech needs it.
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = onnxruntime.InferenceSession(str(folder / MODEL_FILE), options,
                                                    providers=["CPUExecutionProvider"])

    def scores(self, ink: np.ndarray) -> tuple[np.ndarray, float]:
        """Log-probabilities (steps x characters, from left to right) and picture columns per step."""
        line = scale_line(ink)
        width = line.shape[1]
        padded = np.zeros((1, 1, HEIGHT, -(-width // 16) * 16), np.float32)
        padded[0, 0, :, :width] = line
        logp = self.run(padded, width)
        return logp[:(width + 3) // 4], 4 * ink.shape[1] / width

    def run(self, pictures: np.ndarray, width: int, options: onnxruntime.RunOptions | None = None) -> np.ndarray:
        """Run the network on one picture, of which `width` columns hold writing."""
        return self.session.run(None, {"pictures": pictures, "widths": np.array([width])}, options)[0][0]

    def give_back_memory(self) -> None:
        """Drop the working memory, which is otherwise kept for the next line."""
        options = onnxruntime.RunOptions()
        options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
        self.run(np.zeros((1, 1, self.height, 64), np.float32), 64, options)  # it is dropped at the end of a run

    def read(self, scores: np.ndarray) -> str:
        """The most likely text, without knowing what it should be."""
        best = scores.argmax(1)
        fresh = np.r_[True, best[1:] != best[:-1]]
        return "".join(self.letters.get(number, "") for number in best[fresh].tolist())

    def characters(self, text: str) -> list[int]:
        """Model ids; a character the model does not know counts as a space."""
        return [self.ids.get(c, self.ids[" "]) for c in text]

    def find(self, ink: np.ndarray, text: str) -> list[Found]:
        """Find every character of the known text in the picture of its line."""
        return self.locate(*self.scores(ink), text)

    def locate(self, logp: np.ndarray, step: float, text: str) -> list[Found]:
        """The same for a line whose `scores` are known already."""
        order = order_in_line(text)[::-1]  # the picture runs left to right
        ids = self.characters("".join(text[i] for i in order))
        spans, path = best_path(logp, ids)
        found = [None] * len(text)
        for place, (start, end), sure in zip(order, spans, certainties(logp, ids, spans, path)):
            found[place] = Found(start * step, (end + 1) * step, sure)
        return found


def scale_line(ink: np.ndarray) -> np.ndarray:
    """Bring a line to the height and stretch the model was trained on."""
    missing = max(0, ink.shape[1] // FLATTEST - ink.shape[0])
    ink = np.pad(ink.astype(np.float32), ((missing // 2, missing - missing // 2), (0, 0)))
    height, width = ink.shape
    size = (max(MIN_WIDTH, round(width * HEIGHT / height * STRETCH)), HEIGHT)
    how = cv2.INTER_AREA if height > HEIGHT else cv2.INTER_CUBIC
    return np.clip(cv2.resize(ink, size, interpolation=how), 0, 1)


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
