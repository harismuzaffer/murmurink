"""Samples: pieces of ink that stand for one or more letters, and the hand that keeps them."""
from collections import defaultdict
from dataclasses import dataclass, field

import cv2
import numpy as np

from murmurink.handwriting.base_font import BaseFont, redraw
from murmurink.handwriting.cutting import INK, runs_of
from murmurink.handwriting.letters import Letter

FONT_COST = 3.0  # how much readability the writer's own ink may lose before the base font steps in
URDU_FONT_COST = 2.0  # Urdu letters are harder to cut, and a tidy letter of the font is better than a wrong one
Edge = tuple[float, float]  # top and bottom row of a joining stroke


@dataclass(eq=False)
class Sample:
    """Ink of one letter, or of a run of joined letters. Rows count from the top of `ink`."""

    letters: tuple[Letter, ...]
    ink: np.ndarray  # 0 to 1
    base: float  # row of the writing line
    entry: Edge | None = None  # joining stroke at the right edge
    exit: Edge | None = None  # joining stroke at the left edge
    right_pad: int = 0  # columns that hang past the joint, such as dots
    left_pad: int = 0
    cost: float = 0.0  # how doubtful it is that this sample is clean and readable
    from_font: bool = False
    tests: list[float] = field(default_factory=list)  # reader certainties while learning


@dataclass
class Repair:
    """What to avoid in one word, so that the reader finds all of its letters."""

    samples: list[Sample] = field(default_factory=list)
    letters: list[Letter] = field(default_factory=list)  # to be taken from the base font


@dataclass
class Hand:
    """Everything needed to write like one person."""

    stroke: float  # pen width in pixels
    line_height: float
    darkness: float  # grey level of the ink
    font_size: tuple[float, float]  # width and height of the writer's letters relative to the base font
    gaps: dict[str, list[float]]  # sideways room between groups ("letter") and words ("word")
    samples: dict[tuple[Letter, ...], list[Sample]]
    sway: float = 0.0  # how far words stray from a straight line, in pixels
    repairs: dict[str, Repair] = field(default_factory=dict)
    font: BaseFont = field(default_factory=BaseFont)
    language: str = "ar"  # what it writes

    def options(self, letters: tuple[Letter, ...]) -> list[Sample]:
        """Samples for exactly these letters. A single letter always has at least the base font's."""
        if letters not in self.samples and len(letters) == 1:
            self.samples[letters] = [self.font_sample(letters[0])]
        return self.samples.get(letters, [])

    def font_sample(self, letter: Letter) -> Sample:
        """The base font's letter in the writer's size and pen width."""
        mask, baseline = self.font.mask(letter)
        ink, base = redraw(mask, baseline, *self.font_size, self.stroke) or (np.zeros((3, 3), np.float32), 1.0)
        sample = Sample((letter,), ink, base, cost=URDU_FONT_COST if self.language == "ur" else FONT_COST, from_font=True)
        solid = ink > 0.5
        # Joints sit on the writing line; higher parts, such as the arm of a kaf, may reach further out.
        band = solid[max(0, int(base - 2.5 * self.stroke)):int(base + 1.5 * self.stroke)]
        columns = np.flatnonzero(band.any(0))
        near = slice(max(0, int(base - 3 * self.stroke)), int(base + 2 * self.stroke))
        if letter.joined_right and len(columns):
            cut = max(2, columns[-1] - int(self.stroke / 2))
            sample.entry = joint_at(solid[:, cut - 2:cut], base)
            sample.ink[near, cut:] = 0  # opens the round end of the pen stroke
            sample.right_pad = ink.shape[1] - cut
        if letter.joined_left and len(columns):
            cut = columns[0] + int(self.stroke / 2)
            sample.exit = joint_at(solid[:, cut:cut + 2], base)
            sample.ink[near, :cut] = 0
            sample.left_pad = cut
        return sample


def joint_at(columns: np.ndarray, base: float) -> Edge | None:
    """Top and bottom of the joining stroke: the run of ink nearest to the writing line."""
    rows = np.flatnonzero(columns.any(1))
    if len(rows) == 0:
        return None
    run = min(runs_of(rows), key=lambda r: abs(r.mean() - base))
    return float(run[0]), float(run[-1] + 1)


@dataclass
class Mark:
    """Dots or a hamza that can be put on another letter of the same family."""

    ink: np.ndarray
    gap: float  # distance to the letter body
    shift: float  # sideways, from the middle of the body
    side: str


def with_mark(body: Sample, letter: Letter, marks: list[Mark], stroke: float) -> Sample | None:
    """A letter made from a dotless body and dots found elsewhere on the page."""
    if not letter.mark:
        return Sample((letter,), body.ink, body.base, body.entry, body.exit, body.right_pad, body.left_pad, body.cost)
    side = letter.mark[0]
    fitting = [m for m in marks if m.side == side] or marks
    if not fitting:
        return None
    mark = fitting[ord(letter.text[-1]) % min(3, len(fitting))]
    ys, xs = np.nonzero(body.ink > INK)
    height, width = mark.ink.shape
    gap = float(np.clip(mark.gap, 0.5 * stroke, 2 * stroke))
    x = round((xs.min() + xs.max()) / 2 + np.clip(mark.shift, -2 * stroke, 2 * stroke) - width / 2)
    y = round(ys.min() - gap - height + 2) if side == "above" else round(ys.max() + gap - 2)
    up, left = max(0, -y), max(0, -x)
    down, right = max(0, y + height - body.ink.shape[0]), max(0, x + width - body.ink.shape[1])
    ink = np.pad(body.ink, ((up, down), (left, right)))
    spot = ink[y + up:y + up + height, x + left:x + left + width]
    np.maximum(spot, mark.ink, out=spot)

    def moved(edge):
        return (edge[0] + up, edge[1] + up) if edge else None
    return Sample((letter,), ink, body.base + up, moved(body.entry), moved(body.exit),
                  body.right_pad + right, body.left_pad + left, body.cost)


def group_by_letters(samples) -> dict:
    """Samples keyed by the letters they show."""
    found = defaultdict(list)
    for sample in samples:
        found[sample.letters].append(sample)
    return dict(found)


def side_gap(right: np.ndarray, left: np.ndarray, stroke: float) -> float | None:
    """Smallest sideways distance between two shapes, looking a little up and down."""
    tall = np.ones((int(3 * stroke) | 1, 1), np.uint8)
    right = cv2.dilate(right.astype(np.uint8), tall) > 0
    rows = right.any(1) & left.any(1)
    if not rows.any():
        return None
    right_edge = right[rows].argmax(1)
    left_edge = left.shape[1] - 1 - left[rows][:, ::-1].argmax(1)
    return float((right_edge - left_edge).min())
