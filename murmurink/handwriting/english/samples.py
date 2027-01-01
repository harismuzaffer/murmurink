"""Samples of an English hand: pieces of ink that stand for one or more letters.

A Latin word seen in a mirror runs from right to left, like an Arabic one. So samples are kept mirrored, and the code
that joins, spaces and varies Arabic letters is used for them as it is. A finished word is mirrored back.
"""
from dataclasses import dataclass, field

import cv2
import numpy as np

from murmurink.handwriting.base_font import BaseFont, redraw
from murmurink.handwriting.english.cutting import CutWord
from murmurink.handwriting.english.pages import WrittenLine
from murmurink.handwriting.letters import Letter
from murmurink.handwriting.samples import FONT_COST, Repair, Sample

LONGEST = 12  # letters kept together


@dataclass
class EnglishHand:
    """Everything needed to write English like one person. Sizes are in pixels."""

    stroke: float  # pen width
    line_height: float
    darkness: float  # grey level of the ink
    slant: float  # columns to the right for each row upwards; samples are kept without it
    x_height: float
    gaps: dict[str, list[float]]  # sideways room between letters that are not joined, and between words
    joined: float  # share of neighbouring letters that are connected
    sway: float  # how far words stray from a straight line
    samples: dict[str, list[Sample]] = field(default_factory=dict)
    repairs: dict[str, Repair] = field(default_factory=dict)
    font: BaseFont = field(default_factory=BaseFont)
    from_font: dict[str, Sample] = field(default_factory=dict)

    def options(self, text: str) -> list[Sample]:
        """Samples of exactly these letters. A single letter always has the base font's as well, which costs much."""
        own = self.samples.get(text, [])
        return own if len(text) > 1 else [*own, self.font_sample(text)]

    def font_sample(self, letter: str) -> Sample:
        """The base font's letter in the writer's size and pen width."""
        if letter not in self.from_font:
            mask, baseline = self.font.mask(Letter(letter, False, False))
            scale = self.x_height / self.font.body(Letter("x", False, False))[1]
            ink, base = redraw(mask, baseline, scale, scale, self.stroke) or (np.zeros((3, 3), np.float32), 1.0)
            self.from_font[letter] = Sample((letter,), np.ascontiguousarray(ink[:, ::-1]), base, cost=FONT_COST,
                                            from_font=True)
        return self.from_font[letter]


def take_sample(line: WrittenLine, word: CutWord, level: np.ndarray, first: int, last: int) -> Sample | None:
    """Copy the ink of the letters `first` to `last` of a word, mirrored. `level` is the writing line in every column."""
    keep = (word.owner > first) & (word.owner <= last + 1)
    if any(not (word.owner == k + 1).any() for k in range(first, last + 1)):
        return None  # a letter without ink: the reader and the cuts disagree
    others = (word.owner > 0) & ~keep
    rows, columns = np.flatnonzero(keep.any(1)), np.flatnonzero(keep.any(0))
    before = word.joints[first - 1] if first else None
    after = word.joints[last] if last < len(word.places) - 1 else None
    top, bottom = max(0, rows[0] - 2), rows[-1] + 3
    left_edge = before.column if before else columns[0] - 2
    right_edge = after.column if after else columns[-1] + 3
    left, right = min(left_edge, columns[0] - 2), max(right_edge, columns[-1] + 3)
    pad = max(0, -left), max(0, right - keep.shape[1])
    keep, others = (np.pad(mask, ((0, 0), pad)) for mask in (keep, others))
    # The soft rim of the kept strokes, but no ink of the neighbours.
    rim = cv2.dilate(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    rim &= ~(cv2.dilate(others.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) | keep
    ink = np.zeros(keep.shape, np.float32)
    start = word.left - pad[0]
    low, high = max(0, start), min(line.ink.shape[1], start + keep.shape[1])
    ink[:, low - start:high - start] = line.ink[:, low:high]
    ink = np.where(rim, ink, 0)[top:bottom, left + pad[0]:right + pad[0]]
    # Rounded to 256 levels now, so that a saved hand draws exactly the same.
    ink = (np.round(ink * 255) / 255).astype(np.float32)
    middle = int(np.clip(word.left + (left_edge + right_edge) / 2, 0, len(level) - 1))
    return Sample(tuple(word.text[first:last + 1]), np.ascontiguousarray(ink[:, ::-1]), float(level[middle] - top),
                  entry=(float(before.top - top), float(before.bottom - top)) if before else None,
                  exit=(float(after.top - top), float(after.bottom - top)) if after else None,
                  right_pad=int(max(0, left_edge - left)), left_pad=int(max(0, right - right_edge)))
