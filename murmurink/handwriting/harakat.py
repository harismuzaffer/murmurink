"""Harakat over and under a drawn word, as strokes of the writer's pen.

The letters come first and are never touched: a word looks the same with and without harakat. Marks are not cut from
the page, because a page holds too few of each kind and the reader often mistakes them for dots.
"""
import random
import unicodedata
import zlib
from dataclasses import dataclass

import cv2
import numpy as np

from murmurink.handwriting.base_font import smooth_curve
from murmurink.handwriting.cutting import INK
from murmurink.handwriting.drawing import FAINT, Drawing
from murmurink.handwriting.letters import Letter, clean, order_on_paper
from murmurink.handwriting.samples import Hand, Sample

FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652"
HARAKAT = frozenset((FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN))
BELOW = (KASRA, KASRATAN)

# Centre lines, drawn from right to left as by hand. 1 is the length of a fatha; y points down.
LINE = [(0.48, -0.24), (0.1, -0.07), (-0.48, 0.24)]
WAW = [(0.08, 0.02), (-0.1, -0.16), (0.02, -0.42), (0.28, -0.4), (0.38, -0.16), (0.2, 0.16), (-0.42, 0.44)]
STROKES = {
    FATHA: [LINE],
    KASRA: [LINE],
    FATHATAN: [[(x, y - 0.2) for x, y in LINE], [(x, y + 0.2) for x, y in LINE]],
    KASRATAN: [[(x, y - 0.2) for x, y in LINE], [(x, y + 0.2) for x, y in LINE]],
    DAMMA: [WAW],
    DAMMATAN: [[(x + 0.32, y) for x, y in WAW], [(x - 0.34, y) for x, y in WAW]],
    SUKUN: [[(0.02, -0.25), (-0.2, -0.15), (-0.22, 0.1), (0, 0.24), (0.22, 0.1), (0.2, -0.14), (0.0, -0.25)]],
    SHADDA: [[(0.5, -0.24), (0.42, 0.12), (0.22, 0.16), (0.05, -0.16), (-0.02, 0.14), (-0.22, 0.24), (-0.42, 0.12),
              (-0.5, -0.24)]],
}
CURVES = {mark: [np.array(smooth_curve(stroke)) for stroke in strokes] for mark, strokes in STROKES.items()}
SIZE = 0.36  # length of a fatha as a share of the height of an alef
PEN = 0.85  # small marks are written with less pressure
THICKEST = 0.09  # of the height of an alef: with more, the loop of a damma closes
# Room between two written lines, shared out so that the marks of one line never reach those of the line above.
ROOM_ABOVE, ROOM_BELOW = 0.66, 0.33


@dataclass
class Place:
    """Where one letter of a sample is, in the pixels of the sample."""

    tops: np.ndarray  # points (x, y) along the upper edge of its ink, dots included
    bottoms: np.ndarray
    above: float  # column over which a mark belongs
    below: float


def has_harakat(word: str) -> bool:
    return any(c in HARAKAT for c in word)


def without_harakat(word: str) -> str:
    return "".join(c for c in word if c not in HARAKAT)


def marks_of(word: str) -> list[str]:
    """The harakat of each letter of `clean(word)`."""
    marks = []
    for c in unicodedata.normalize("NFKC", word):
        if c in HARAKAT and marks:
            marks[-1] += c * (c not in marks[-1])
        elif clean(c):
            marks.append("")
    return marks


class HarakatPen:
    """Adds harakat in the size and pen width of one hand."""

    def __init__(self, hand: Hand):
        self.hand = hand
        alef, _ = hand.font.mask(Letter("ا", False, False))
        self.alef = alef.shape[0] * hand.font_size[1]
        self.unit = SIZE * self.alef
        self.width = max(1.5, min(PEN * hand.stroke, THICKEST * self.alef))
        self.places: dict[int, list[Place]] = {}  # by sample; finding the letters in a long one takes a while

    def add(self, drawing: Drawing, word: str, seed: int) -> tuple[Drawing, int]:
        """The drawing of a word with the harakat of its text, and how far they stick out on its left."""
        rng = random.Random(zlib.crc32(f"{word}|{seed}|harakat".encode()))
        room = int(2.5 * self.unit + self.hand.stroke)
        sheet = Sheet(np.pad(drawing.ink, room), drawing.base + room, self)
        for text, place, move in self.letters_with_marks(drawing, word):
            move = move + [[0, 0, room], [0, 0, room]]
            for marks in stacks(text):
                sheet.add(marks, place, move, rng)
        columns = np.flatnonzero(sheet.ink.max(0) > FAINT)
        return Drawing(sheet.ink, sheet.base, drawing.samples), int(sheet.left - columns[0])

    def letters_with_marks(self, drawing: Drawing, word: str) -> list[tuple[str, Place, np.ndarray]]:
        """Marks with the letter they belong to, from right to left."""
        marks, text = marks_of(word), clean(word)
        for i in range(1, len(text)):
            if FATHATAN in marks[i - 1] and text[i] == "ا":
                # Written over the alef by most people, whichever of the two letters has it in the text.
                marks[i - 1] = marks[i - 1].replace(FATHATAN, "")
                marks[i] = FATHATAN
        in_order = iter([marks[i] for i in order_on_paper(text)])
        found = []
        for sample, move in zip(drawing.samples, drawing.moves):
            texts = [next(in_order) for letter in sample.letters for _ in letter.text]
            if any(texts):
                if id(sample) not in self.places:
                    self.places[id(sample)] = find_letters(sample, self.hand)
                found += [(t, place, move) for t, place in zip(texts, self.places[id(sample)]) if t]
        return found


class Sheet:
    """The word while marks are added. Each finds the nearest free spot to where it belongs."""

    def __init__(self, ink: np.ndarray, base: float, pen: HarakatPen):
        self.ink, self.base, self.pen = ink, base, pen
        self.highest = base - ROOM_ABOVE * pen.hand.line_height
        self.lowest = base + ROOM_BELOW * pen.hand.line_height
        columns = np.flatnonzero(ink.max(0) > FAINT)
        self.right, self.left = columns[-1], columns[0]
        self.last = {True: np.inf, False: np.inf}  # middle of the last mark below and above
        clearance = max(1, round(0.5 * pen.width))
        self.near = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * clearance + 1, 2 * clearance + 1))

    def add(self, marks: str, place: Place, move: np.ndarray, rng: random.Random) -> None:
        """Draw one mark, or a shadda with its vowel, at its letter."""
        unit, below = self.pen.unit, marks in BELOW
        picture = draw_marks(marks, unit * rng.uniform(0.93, 1.07), self.pen.width, rng.uniform(-0.1, 0.1))
        height, width = picture.shape
        edge = on_sheet(place.bottoms if below else place.tops, move)
        aim_x = on_sheet(np.array([[place.below if below else place.above, self.base]]), move)[0, 0]
        aim_x += rng.uniform(-0.1, 0.1) * unit
        # Every spot near the letter: `x` and `y` are the middle of the mark.
        reach = int(1.6 * unit)
        x = np.arange(max(width // 2, int(aim_x) - reach), min(self.ink.shape[1] - width // 2, int(aim_x) + reach + 1))
        limit = beside(edge, x, width / 2, below)
        if not below:
            # Not down in the bowl of a ba.
            limit = np.minimum(limit, np.percentile(edge[:, 1], 10) + 0.3 * unit)
        gap = height / 2 + 0.6 * self.pen.width
        side = 1 if below else -1
        aim_y = np.interp(aim_x, x, limit) + side * gap
        first, last = sorted((aim_y - side * 1.5 * unit, aim_y + side * 1.5 * unit))
        y = np.arange(max(height // 2, int(first)), min(self.ink.shape[0] - height // 2, int(last) + 1))
        outside = np.maximum(self.highest - (y - height / 2), (y + height / 2) - self.lowest).clip(0)
        sticks_out = np.maximum(x + width / 2 - self.right, self.left - (x - width / 2)).clip(0)
        wrong_side = (side * (limit + side * gap - y[:, None])).clip(0)  # beside or inside its own letter
        # Past the edge of its letter a mark soon seems to belong to the next one.
        away = np.maximum(x - edge[:, 0].max(), edge[:, 0].min() - x).clip(0)
        # Marks are read in the order of their letters, so each stands to the left of the one before.
        too_early = (x - self.last[below] + 0.5 * unit).clip(0)
        cost = (((x - aim_x) / (0.6 * unit)) ** 2 + (away / (0.4 * unit)) ** 2
                + 0.5 * (sticks_out / unit) ** 2 + 4 * too_early / unit
                + (1.2 * np.abs(y - aim_y) + 8 * outside)[:, None] / unit
                + 3 * wrong_side / unit + 30 * self.overlap(picture, x, y))
        row, column = np.unravel_index(cost.argmin(), cost.shape)
        top, left = y[row] - height // 2, x[column] - width // 2
        spot = self.ink[top:top + height, left:left + width]
        np.maximum(spot, picture, out=spot)
        self.last[below] = x[column]

    def overlap(self, picture: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Share of the mark that would touch ink, for its middle at each `y` and `x`."""
        height, width = picture.shape
        top, left = y[0] - height // 2, x[0] - width // 2
        around = self.ink[top:top + len(y) + height - 1, left:left + len(x) + width - 1]
        taken = cv2.dilate((around > INK).astype(np.uint8), self.near).astype(np.float32)
        mark = (picture > INK).astype(np.float32)
        return cv2.matchTemplate(taken, mark, cv2.TM_CCORR) / mark.sum()


def stacks(marks: str) -> list[str]:
    """What is drawn as one piece: a shadda carries its vowel, but a kasra stays below the letter."""
    below = "".join(c for c in marks if c in BELOW)
    above = "".join(sorted((c for c in marks if c not in BELOW), key=lambda c: c != SHADDA))
    return [some for some in (above, below) if some]


def draw_marks(marks: str, unit: float, width: float, turn: float) -> np.ndarray:
    """A picture of marks, the first at the bottom."""
    lines, lift = [], 0.0
    for mark in marks:
        points = CURVES[mark]
        bottom = max(line[:, 1].max() for line in points)
        if lines:
            # Closer than their boxes, because a slanted stroke leaves room under one end.
            points = [line - (0, bottom - lift + 0.12 + width / unit) for line in points]
        lift = min(line[:, 1].min() for line in points)
        lines += points
    turned = [line @ np.array([[np.cos(turn), np.sin(turn)], [-np.sin(turn), np.cos(turn)]]) * unit for line in lines]
    low = np.min([line.min(0) for line in turned], 0) - width / 2 - 1
    size = np.ceil(np.max([line.max(0) for line in turned], 0) + width / 2 + 1 - low).astype(int)
    # Drawn 4 times larger, so that shrinking makes the edge as soft as scanned ink.
    big = np.zeros((size[1] * 4, size[0] * 4), np.uint8)
    for line in turned:
        cv2.polylines(big, [np.round((line - low) * 4).astype(np.int32)], False, 255, max(1, round(width * 4)))
    return cv2.resize(big, (int(size[0]), int(size[1])), interpolation=cv2.INTER_AREA).astype(np.float32) / 255


def on_sheet(points: np.ndarray, move: np.ndarray) -> np.ndarray:
    return points @ move[:, :2].T + move[:, 2]


def beside(edge: np.ndarray, x: np.ndarray, half: float, below: bool) -> np.ndarray:
    """The highest (or lowest) point of a letter's edge under (or over) a mark at each `x`."""
    covered = np.abs(edge[:, 0] - x[:, None]) <= half
    rows = np.where(covered, edge[:, 1], -np.inf if below else np.inf)
    nearest = edge[np.abs(edge[:, 0] - x[:, None]).argmin(1), 1]
    found = rows.max(1) if below else rows.min(1)
    return np.where(np.isfinite(found), found, nearest)


def find_letters(sample: Sample, hand: Hand) -> list[Place]:
    """The places of the letters in a sample, one for each character of its text."""
    solid = sample.ink > INK
    columns = np.flatnonzero(solid.any(0))
    if len(columns) == 0:
        columns = np.array([0])
    first, last = columns[0], columns[-1] + 1
    ends = split_run(sample, solid, hand)
    places = []
    for number, letter in enumerate(sample.letters):
        left, right = ends[number + 1], ends[number]
        # Dots and tails that hang past the joint belong to the letter at that end.
        left = first if number == len(sample.letters) - 1 else left
        right = last if number == 0 else right
        if len(letter.text) == 2:  # lam-alef: the lam is the stroke on the right
            middle = (left + right) // 2
            places += [place_of(solid, middle, right, sample.base, hand, "ل"),
                       place_of(solid, left, middle, sample.base, hand, letter.text[1])]
        else:
            places.append(place_of(solid, left, right, sample.base, hand, letter.text))
    return places


def place_of(solid: np.ndarray, left: int, right: int, base: float, hand: Hand, text: str) -> Place:
    """The edges of the ink between two columns, and the columns where marks belong."""
    left, right = int(left), max(int(right), int(left) + 1)
    part = solid[:, left:right]
    inked = np.flatnonzero(part.any(0))
    if len(inked) == 0:
        middle = (left + right) / 2
        edge = np.array([[middle, base]])
        return Place(edge, edge, middle, middle)
    tops = part[:, inked].argmax(0)
    bottoms = len(part) - 1 - part[::-1][:, inked].argmax(0)
    x = inked + left
    if text in "اأآٱل":  # a mark belongs at the tip of the stem
        above = x[tops <= tops.min() + hand.stroke].mean()
    else:
        # Tails under the line do not count: the mark of a ra or a mim sits over its head.
        over = x[tops < base + 0.5 * hand.stroke]
        above = (over[0] + over[-1]) / 2 if len(over) else (x[0] + x[-1]) / 2
    # The arm of a kaf reaches far to the side, high over the line: nothing belongs under it.
    under = x[bottoms > base - 2 * hand.stroke]
    below = (under[0] + under[-1]) / 2 if len(under) else (x[0] + x[-1]) / 2
    return Place(np.stack([x, tops], 1).astype(float), np.stack([x, bottoms], 1).astype(float), float(above),
                 float(below))


def split_run(sample: Sample, solid: np.ndarray, hand: Hand) -> list[int]:
    """Columns where the letters of a run end, from its right edge to its left edge.

    Chosen together (dynamic programming): each letter about as wide as in the base font, its dots inside it, and the
    cuts through thin strokes.
    """
    right, left = solid.shape[1] - sample.right_pad, sample.left_pad
    letters = sample.letters
    if len(letters) == 1:
        return [right, left]
    usual = np.array([hand.font.mask(letter)[0].shape[1] for letter in letters], float)
    usual *= (right - left) / usual.sum()
    dots = dots_of(solid, sample.base)
    cuts = np.unique(np.linspace(0, right - left, max(len(letters) + 1, (right - left) // 2)).astype(int))
    ink = solid[:, right - 1 - cuts.clip(0, right - left - 1)].sum(0) / hand.stroke
    at_cut = 0.5 * np.abs(ink - 1).clip(0, 4)
    at_cut[[0, -1]] = 0
    widths = cuts[None, :] - cuts[:, None]  # from cut (row) to cut (column)
    best, before = np.where(cuts == 0, 0.0, np.inf), []
    for letter, wide in zip(letters, usual):
        cost = ((widths - wide) / (0.35 * wide + hand.stroke)) ** 2
        side = letter.mark[0] if letter.mark else None
        fits = np.zeros(widths.shape, int)
        for column, dot_side in dots:
            inside = (cuts[:, None] <= right - column) & (right - column < cuts[None, :])
            if dot_side == side:
                fits += inside
            else:
                cost = cost + 1.5 * inside
        cost = cost + 2.0 * ((fits == 0) & (side is not None))
        total = np.where(widths > 0, best[:, None] + cost + at_cut, np.inf)
        before.append(total.argmin(0))
        best = total.min(0)
    ends = [len(cuts) - 1]
    for step in before[::-1]:
        ends.append(step[ends[-1]])
    return [int(right - cuts[end]) for end in ends[::-1]]


def dots_of(solid: np.ndarray, base: float) -> list[tuple[float, str]]:
    """Column and side of each dot or hamza of a run: the pieces apart from its body."""
    _, _, stats, middles = cv2.connectedComponentsWithStats(solid.astype(np.uint8))
    if len(stats) < 3:
        return []
    body = 1 + stats[1:, 4].argmax()
    return [(middles[i][0], "above" if middles[i][1] < base else "below") for i in range(1, len(stats)) if i != body]
