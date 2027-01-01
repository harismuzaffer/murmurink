"""The network that chooses the harakat, written with numpy only: it is small, and torch alone takes 200 MB.

The weights are Ichkil 0.3 by Maaouia BenHamed (MIT). It sees one character at a time: three layers of recurrent units
that read the text in both directions, two layers of attention over the whole text, eight small networks whose
answers are averaged, and a choice between 16 combinations of marks for each character.
"""
import json
import math
from pathlib import Path

import numpy as np
from safetensors.numpy import load_file

from murmurink.harakat.vowels import DAMMA, DAMMATAN, FATHA, FATHATAN, KASRA, KASRATAN, SHADDA, SUKUN

# The order of the model's answers. 0 stands for anything that is not a letter, 1 for a letter without a mark.
MARKS = ("", "", FATHA, DAMMA, KASRA, SUKUN, SHADDA, SHADDA + FATHA, SHADDA + DAMMA, SHADDA + KASRA,
         FATHATAN, DAMMATAN, KASRATAN, SHADDA + FATHATAN, SHADDA + DAMMATAN, SHADDA + KASRATAN)
SAME = str.maketrans("ٱیکہ", "ايكه")  # letters that the model knows in one form only
UNKNOWN = 1
RECURRENT_LAYERS, ATTENTION_LAYERS, HEADS, EXPERTS = 3, 2, 8, 8


class Network:
    """The model with its weights."""

    def __init__(self, folder: Path):
        self.number = json.loads((folder / "characters.json").read_text(encoding="utf-8"))
        self.weights = load_file(folder / "model.safetensors")

    def marks(self, text: str) -> list[str]:
        """The marks for each character of a text without harakat."""
        if not text:
            return []
        numbers = [self.number.get(c, UNKNOWN) for c in text.translate(SAME)]
        return [MARKS[best] for best in self.scores(numbers).argmax(1)]

    def scores(self, numbers: list[int]) -> np.ndarray:
        """One row of 16 scores per character."""
        w = self.weights
        embedded = x = w["embedding.weight"][numbers]
        for layer in range(RECURRENT_LAYERS):
            backwards = self.read(x[::-1], f"l{layer}_reverse")[::-1]
            x = np.concatenate([self.read(x, f"l{layer}"), backwards], 1)
        x = self.normalise(x + embedded, "context_norm")
        for layer in range(ATTENTION_LAYERS):
            name = f"attn_blocks.{layer}"
            x = x + w[f"{name}.scale1"] * self.attend(self.normalise(x, f"{name}.norm1"), f"{name}.attn")
            wide = gelu(self.linear(self.normalise(x, f"{name}.norm2"), f"{name}.ff.0"))
            x = x + w[f"{name}.scale2"] * self.linear(wide, f"{name}.ff.3")
        answers = 0
        for expert in range(EXPERTS):
            name = f"experts.{expert}"
            wide = gelu(self.linear(x * w[f"{name}.gate"], f"{name}.fc1"))
            answers = answers + self.linear(wide, f"{name}.fc2")
        return self.linear(self.normalise(answers / EXPERTS, "feature_norm"), "classifier")

    def read(self, x: np.ndarray, layer: str) -> np.ndarray:
        """One layer of gated recurrent units (GRU), from the first row to the last."""
        w = self.weights
        size = w[f"context_gru.weight_hh_{layer}"].shape[1]
        from_input = x @ w[f"context_gru.weight_ih_{layer}"].T + w[f"context_gru.bias_ih_{layer}"]
        recurrent, bias = w[f"context_gru.weight_hh_{layer}"], w[f"context_gru.bias_hh_{layer}"]
        memory, memories = np.zeros(size, np.float32), np.empty((len(x), size), np.float32)
        for step, given in enumerate(from_input):
            remembered = recurrent @ memory + bias
            gates = 1 / (1 + np.exp(-given[:2 * size] - remembered[:2 * size]))
            reset, keep = gates[:size], gates[size:]
            new = np.tanh(given[2 * size:] + reset * remembered[2 * size:])
            memory = memories[step] = new + keep * (memory - new)
        return memories

    def attend(self, x: np.ndarray, name: str) -> np.ndarray:
        """Attention: every character looks at all the others."""
        w, (length, size) = self.weights, x.shape
        mixed = x @ w[f"{name}.in_proj_weight"].T + w[f"{name}.in_proj_bias"]
        query, key, value = mixed.reshape(length, 3, HEADS, size // HEADS).transpose(1, 2, 0, 3)
        likeness = query @ key.transpose(0, 2, 1) / math.sqrt(size // HEADS)
        share = np.exp(likeness - likeness.max(-1, keepdims=True))
        share /= share.sum(-1, keepdims=True)
        return self.linear((share @ value).transpose(1, 0, 2).reshape(length, size), f"{name}.out_proj")

    def linear(self, x: np.ndarray, name: str) -> np.ndarray:
        return x @ self.weights[f"{name}.weight"].T + self.weights[f"{name}.bias"]

    def normalise(self, x: np.ndarray, name: str) -> np.ndarray:
        centred = x - x.mean(-1, keepdims=True)
        spread = np.sqrt((centred ** 2).mean(-1, keepdims=True) + 1e-5)
        return centred / spread * self.weights[f"{name}.weight"] + self.weights[f"{name}.bias"]


def gelu(x: np.ndarray) -> np.ndarray:
    """x times the normal distribution up to x. numpy has no error function, so this uses formula 7.1.26 of
    Abramowitz and Stegun, which is right to 1.5e-7."""
    size = np.abs(x) / math.sqrt(2)
    t = 1 / (1 + 0.3275911 * size)
    series = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    tail = series * np.exp(-size * size) / 2
    return x * np.where(x > 0, 1 - tail, tail)
