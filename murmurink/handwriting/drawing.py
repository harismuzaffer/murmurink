"""Write words with a hand's samples."""
import random
import zlib
from dataclasses import dataclass, field

import cv2
import numpy as np

from murmurink.handwriting.cutting import INK
from murmurink.handwriting.letters import Letter, as_drawn, clean, split_groups
from murmurink.handwriting.samples import Hand, Repair, Sample, side_gap

# No hand repeats a letter exactly. These changes are too small to make one unclear.
SIZE_CHANGE = 0.03  # share of the size
SLANT_CHANGE = 0.035  # sideways shift per pixel of height, about 2 degrees
NARROW = 8  # letters up to this many pen widths, such as an alef with its foot
FAINT = 0.02  # paler ink cannot be seen
KEPT_PATHS = 6  # cheapest beginnings that are followed while choosing samples


@dataclass
class Drawing:
    """A piece of drawn ink, its writing line, and the samples it was made of in drawing order."""

    ink: np.ndarray
    base: float
    samples: list[Sample]
    moves: list[np.ndarray] = field(default_factory=list)  # per sample: where a point of its ink went (2 x 3 matrix)


@dataclass
class Placed:
    ink: np.ndarray
    x: int
    base: float


def draw_word(hand: Hand, word: str, seed: int, repair: Repair | None = None, practising: bool = False) -> Drawing:
    """Draw a word. The same word and seed always give the same ink.

    `practising` spreads the use evenly over all samples, so that the reader can test each of them.
    """
    text = clean(word, hand.language)
    # crc32, because Python's own hash changes with every start.
    rng = random.Random(zlib.crc32(f"{text}|{seed}".encode()))
    repair = repair or hand.repairs.get(text) or Repair()
    placed, used, moves = [], [], []
    for letters in split_groups(as_drawn(text), hand.language):
        samples = choose_samples(hand, letters, rng, repair, practising)
        used += samples
        ink, base, moves_in_group = join(samples, hand.stroke)
        ink, base, change = vary(ink, base, rng)
        moves.append([change @ np.vstack([move, (0, 0, 1)]) for move in moves_in_group])
        x = 0
        if placed:
            x = left_of(placed[-1], ink, base, gap(hand, "letter", rng), hand.stroke)
            if not letters[0].text[0].isalnum() and letters[0].text != "ء":
                # Punctuation must not slide under the tail of the letter before it.
                x = min(x, placed[-1].x - ink.shape[1])
        placed.append(Placed(ink, x, base))
    if not placed:
        raise ValueError("There is nothing to draw in this word")
    for group, corner in zip(moves, corners(placed)):
        for move in group:
            move[:, 2] += corner
    return Drawing(*paste(placed), used, [move for group in moves for move in group])


def gap(hand: Hand, kind: str, rng: random.Random) -> float:
    """Room between two groups or two words, as this writer leaves it."""
    values = hand.gaps[kind]
    if len(values) < 4:
        return hand.stroke * (1.0 if kind == "letter" else 6.0)
    return rng.uniform(*np.percentile(values, [35, 65]))


def choose_samples(hand: Hand, letters: list[Letter], rng, repair: Repair, practising: bool) -> list[Sample]:
    """Cheapest way to cover the group: few joints, clean samples, joints that fit (dynamic programming)."""
    n = len(letters)
    paths = [[] for _ in range(n + 1)]  # per position: (cost, last sample, path before it)
    paths[0] = [(0.0, None, None)]
    avoided = {id(sample) for sample in repair.samples}
    for start in range(n):
        for end in range(start + 1, n + 1):
            for sample in hand.options(tuple(letters[start:end])):
                own = 1.0 + sample.cost + rng.uniform(0, 0.5)
                if practising:
                    own = 1.0 + 0.5 * sample.cost + 1.5 * len(sample.tests)
                if id(sample) in avoided:
                    own += 5.0
                if not sample.from_font and any(letter in repair.letters for letter in sample.letters):
                    own += 9.0
                options = [(path[0] + own + joint_cost(path[1], sample, hand.stroke), sample, path)
                           for path in paths[start]]
                paths[end].append(min(options, key=lambda path: path[0]))
        paths[start + 1] = sorted(paths[start + 1], key=lambda path: path[0])[:KEPT_PATHS]
    chosen = []
    _, sample, before = paths[n][0]
    while sample is not None:
        chosen.append(sample)
        _, sample, before = before
    return chosen[::-1]


def vary(ink: np.ndarray, base: float, rng: random.Random) -> tuple[np.ndarray, float, np.ndarray]:
    """Change size and slant a little, so that the same letters do not look like copies. Also returns the change."""
    wide, tall = 1 + rng.uniform(-SIZE_CHANGE, SIZE_CHANGE), 1 + rng.uniform(-SIZE_CHANGE, SIZE_CHANGE)
    slant = rng.uniform(-SLANT_CHANGE, SLANT_CHANGE)
    height, width = ink.shape
    # Leaning moves the top one way and the bottom the other, so both sides need room.
    side = int(np.ceil(abs(slant) * height)) + 1
    size = (int(np.ceil(width * wide)) + 2 * side, int(np.ceil(height * tall)) + 1)
    move = np.float32([[wide, slant, side - slant * base], [0, tall, 0]])
    varied = cv2.warpAffine(ink, move, size, flags=cv2.INTER_LINEAR, borderValue=0)
    columns = np.flatnonzero(varied.max(0) > FAINT)
    if len(columns) == 0:
        return ink, base, np.eye(2, 3)
    # The empty sides would count as room between letters.
    change = np.float64(move) - [[0, 0, columns[0]], [0, 0, 0]]
    return varied[:, columns[0]:columns[-1] + 1], base * tall, change


def joint_cost(right: Sample | None, left: Sample, stroke: float) -> float:
    """How badly two joining strokes fit: difference in height and in thickness."""
    if right is None or right.exit is None or left.entry is None:
        return 0.0
    rise = (sum(right.exit) / 2 - right.base) - (sum(left.entry) / 2 - left.base)
    thickness = (right.exit[1] - right.exit[0]) - (left.entry[1] - left.entry[0])
    return 0.25 * abs(rise) / stroke + 0.3 * abs(thickness) / stroke


def join(samples: list[Sample], stroke: float) -> tuple[np.ndarray, float, list[np.ndarray]]:
    """Draw samples as one connected group, from right to left. Also returns where each sample went."""
    placed, x, before = [], 0, None
    for sample in samples:
        ink, base = bend_to(before, sample, stroke)
        placed.append(Placed(ink, x - (ink.shape[1] - sample.right_pad), base))
        x -= ink.shape[1] - sample.right_pad - sample.left_pad
        before = sample
    moves = [np.array([[1, 0, x], [0, 1, y + p.base - sample.base]], float)
             for sample, p, (x, y) in zip(samples, placed, corners(placed))]
    return *paste(placed), moves


def bend_to(before: Sample | None, sample: Sample, stroke: float) -> tuple[np.ndarray, float]:
    """Slide and taper the start of a sample so that its joining stroke continues the one before."""
    if before is None or before.exit is None or sample.entry is None:
        return sample.ink, sample.base
    top, bottom = (row - before.base + sample.base for row in before.exit)
    shift = (top + bottom) / 2 - sum(sample.entry) / 2
    ratio = np.clip((bottom - top) / max(1.0, sample.entry[1] - sample.entry[0]), 0.6, 1.6)
    # Extra rows, or tails that move would be cut off flat.
    pad = int(abs(shift) + stroke) + 2
    ink = np.pad(sample.ink, ((pad, pad), (0, 0)))
    height, width = ink.shape
    edge = width - sample.right_pad
    distance = np.clip(edge - 1 - np.arange(width), 0, None).astype(np.float32)
    blend = np.clip(1 - distance / max(2.0 * stroke, 0.5 * edge), 0, 1)
    blend = blend * blend * (3 - 2 * blend)
    taper = np.clip(1 - distance / (2.5 * stroke), 0, 1)
    if edge < NARROW * stroke and sample.exit is None:
        # Bending would tear a hamza above an alef, so the letter moves as a whole. Not with a joint
        # on its left, which must stay where the next letter expects it.
        blend, taper = np.ones_like(blend), np.ones_like(taper)
    scale = 1 + (ratio - 1) * taper
    middle = sum(sample.entry) / 2 + pad
    rows = np.arange(height, dtype=np.float32)[:, None]
    # Only the joint gets thicker or thinner; what is above and below it keeps its shape.
    from_middle = rows - middle - shift * blend
    at_joint = np.clip(from_middle, -1.5 * stroke, 1.5 * stroke)
    map_y = (middle + from_middle + at_joint * (1 / scale - 1)).astype(np.float32)
    map_x = np.broadcast_to(np.arange(width, dtype=np.float32), ink.shape).copy()
    return cv2.remap(ink, map_x, map_y, cv2.INTER_LINEAR, borderValue=0), sample.base + pad


def left_of(before: Placed, ink: np.ndarray, base: float, room: float, stroke: float) -> int:
    """Column for `ink` so that it sits `room` pixels to the left of the shape before it."""
    top = int(max(before.base, base)) + 1
    height = top + int(max(before.ink.shape[0] - before.base, ink.shape[0] - base)) + 2
    right = np.zeros((height, before.ink.shape[1]), bool)
    left = np.zeros((height, ink.shape[1]), bool)
    right_top, left_top = int(top - before.base), int(top - base)
    right[right_top:right_top + before.ink.shape[0]] = before.ink > INK
    left[left_top:left_top + ink.shape[0]] = ink > INK
    distance = side_gap(right, left, stroke)
    if distance is None:
        return round(before.x - room - ink.shape[1])
    # Letters may tuck under each other, but by no more than half of the smaller one.
    limit = before.x - ink.shape[1] + 0.5 * min(ink.shape[1], before.ink.shape[1])
    return round(min(before.x + distance - room, limit))


def corners(placed: list[Placed]) -> list[tuple[int, int]]:
    """Column and row where `paste` puts the top left corner of each shape."""
    left = min(p.x for p in placed)
    base = max(round(p.base) for p in placed)
    return [(p.x - left, base - round(p.base)) for p in placed]


def paste(placed: list[Placed]) -> tuple[np.ndarray, float]:
    """Merge shapes on one writing line into one picture."""
    left = min(p.x for p in placed)
    right = max(p.x + p.ink.shape[1] for p in placed)
    base = max(round(p.base) for p in placed)
    below = max(p.ink.shape[0] - round(p.base) for p in placed)
    canvas = np.zeros((base + max(1, below), right - left), np.float32)
    for p, (x, top) in zip(placed, corners(placed)):
        spot = canvas[top:top + p.ink.shape[0], x:x + p.ink.shape[1]]
        np.maximum(spot, p.ink, out=spot)
    return canvas, float(base)


def trim(drawing: Drawing) -> tuple[np.ndarray, float]:
    """Cut away the empty edges. Returns the ink and its writing line, which may lie outside it."""
    ys, xs = np.nonzero(drawing.ink > FAINT)
    if len(ys) == 0:
        raise ValueError("The base font has none of the characters of this word")
    return drawing.ink[ys.min():ys.max() + 1, xs.min():xs.max() + 1], drawing.base - ys.min()
