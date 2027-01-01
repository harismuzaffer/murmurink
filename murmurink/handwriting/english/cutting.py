"""Cut the words of a line into letters, joined or not."""
from dataclasses import dataclass

import cv2
import numpy as np

from murmurink.handwriting.cutting import INK, runs_of
from murmurink.handwriting.english.pages import Place, WrittenLine

DOTTED = set("ij")
IN_PARTS = set("ij!?:;\"")  # what is written with a dot or in two equal strokes
TALLEST_JOINT = 2.6  # in pen widths; a taller crossing means that a letter itself was cut
SMALL_PIECE = 0.3  # a loose piece up to this share of its letter is not a part of it
DOT = 3.0  # longest side of dirt or of a full stop, in pen widths


@dataclass
class Joint:
    """Where a cut goes through ink that connects two letters."""

    column: int
    top: int
    bottom: int


@dataclass
class CutWord:
    """`owner` has the size of the line's picture from column `left` on: 1 + index of the letter, 0 for paper."""

    text: str
    sure: bool
    places: list[Place]
    left: int
    owner: np.ndarray
    joints: list[Joint | None]  # between each two letters; None where the pen was lifted
    clean: list[bool]  # whether that cut is usable: at most one thin stroke


def cut_line(line: WrittenLine) -> list[CutWord]:
    """Cut a line into words and each word into letters."""
    places = [place for word in line.words for place in word.places]
    if not places:
        return []
    solid = line.ink > INK
    region = np.zeros((solid.shape[0], solid.shape[1] + 1), np.int32)
    seams = [seam(line.ink, a, b, line.stroke) for a, b in zip(places, places[1:])]
    for path in seams:
        region[np.arange(len(solid)), path] += 1
    region = np.cumsum(region, 1)[:, :-1]
    letters = [place.letter for place in places]
    owner = np.where(solid, keep_whole(region, solid, letters, line.stroke) + 1, 0)
    owner = tidy(owner, letters, line.stroke)
    joints = [joint_at_seam(owner, path, k + 1, line.stroke) for k, path in enumerate(seams)]
    result, start = [], 0
    for word in line.words:
        end = start + len(word.places)
        own = np.where((owner > start) & (owner <= end), owner - start, 0)
        columns = np.flatnonzero(own.any(0))
        if len(columns):
            left = int(columns[0])
            between = joints[start:end - 1]
            result.append(CutWord(word.text, word.sure, word.places, left, own[:, left:columns[-1] + 1],
                                  [joint and Joint(joint.column - left, joint.top, joint.bottom) for joint, _ in between],
                                  [clean for _, clean in between]))
        start = end
    return result


def seam(ink: np.ndarray, a: Place, b: Place, stroke: float) -> np.ndarray:
    """The path from top to bottom between two letters that crosses as little ink as possible: a column per row."""
    height, width = ink.shape
    reach = max(0.0, 0.15 * (b.centre - a.centre))
    low = int(np.clip(a.centre + reach - stroke, 0, width - 3))
    high = int(np.clip(b.centre - reach + stroke, low + 3, width))
    middle = (a.centre + b.centre) / 2 - low
    away = np.abs(np.arange(high - low) - middle) / max(1.0, b.centre - a.centre)
    # Ink costs most; without ink the path stays near the middle, and it dislikes to run aside.
    cost = 3 * ink[:, low:high] + (0.02 + 0.12 * away ** 2)[None]
    total, back = cost[0].copy(), np.zeros(cost.shape, np.int8)
    for y in range(1, height):
        options = np.stack([np.r_[np.inf, total[:-1]] + 0.03, total, np.r_[total[1:], np.inf] + 0.03])
        back[y] = options.argmin(0) - 1
        total = options.min(0) + cost[y]
    path = np.zeros(height, int)
    path[-1] = total.argmin()
    for y in range(height - 1, 0, -1):
        path[y - 1] = path[y] + back[y, path[y]]
    return path + low


def keep_whole(region: np.ndarray, solid: np.ndarray, letters: list[str], stroke: float) -> np.ndarray:
    """Give a stroke that a seam only grazes to one letter, and a dot to the nearest i or j."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid.astype(np.uint8), connectivity=8)
    many = len(letters)
    ys, xs = np.nonzero(solid)
    stroke_of, letter_of = labels[ys, xs], region[ys, xs]
    votes = np.bincount(stroke_of * many + letter_of, minlength=count * many).reshape(count, many).astype(float)
    totals = votes.sum(0)
    new = np.full((count, many), -1)  # stroke, letter: the letter that this part of it goes to instead
    middle_row = np.median(ys) if len(ys) else 0
    for label in range(1, count):
        own = votes[label]
        x, y, wide, high, area = stats[label]
        if max(wide, high) < 4 * stroke and y + high < middle_row:  # perhaps the dot of an i
            near = [k for some in np.flatnonzero(own) for k in range(max(0, some - 1), min(many, some + 2))
                    if letters[k] in DOTTED]
            if near:
                spots = [np.median(xs[letter_of == k]) if totals[k] else -1e9 for k in near]
                new[label, :] = near[int(np.argmin(np.abs(np.array(spots) - (x + wide / 2))))]
                continue
        most = int(own.argmax())
        if own[most] == area:
            continue
        others = np.flatnonzero(own * (np.arange(many) != most))
        # Not if another letter would lose most of itself.
        if own[most] > 0.75 * area and all(own[k] < 0.35 * totals[k] for k in others):
            new[label, :] = most
    result = region.copy()
    changed = new[stroke_of, letter_of]
    result[ys[changed >= 0], xs[changed >= 0]] = changed[changed >= 0]
    return result


def tidy(owner: np.ndarray, letters: list[str], stroke: float) -> np.ndarray:
    """Remove what does not belong to a letter: a piece that a seam cut off its neighbour goes back there, and dirt or
    the tail of a letter on the line above goes away. All of them would be drawn again in every word."""
    owner = owner.copy()
    for number, letter in enumerate(letters, start=1):
        columns = np.flatnonzero((owner == number).any(0))
        if not len(columns):
            continue
        left, right = max(0, columns[0] - 1), columns[-1] + 2
        window = owner[:, left:right]  # a view, so that changes reach `owner`
        count, labels, stats, _ = cv2.connectedComponentsWithStats((window == number).astype(np.uint8), connectivity=8)
        if count < 3:
            continue
        main = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
        for label in range(1, count):
            x, y, wide, high, area = stats[label]
            if label == main or area > SMALL_PIECE * stats[main, cv2.CC_STAT_AREA]:
                continue
            piece = labels == label
            around = window[(cv2.dilate(piece.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & ~piece]
            neighbours = around[(around > 0) & (around != number)]
            if len(neighbours):
                window[piece] = np.bincount(neighbours).argmax()
            elif letter not in IN_PARTS and (max(wide, high) < DOT * stroke or is_apart(stats, main, label)
                                             or letter.isalpha() and is_beside(stats, main, label)):
                window[piece] = 0
    return owner


def is_apart(stats: np.ndarray, main: int, label: int) -> bool:
    """Whether a loose stroke is wholly above or below its letter, with much paper in between."""
    _, top, _, high, _ = stats[main]
    _, y, _, own_high, _ = stats[label]
    room = max(top - (y + own_high), y - (top + high))
    return room > 0.5 * high


def is_beside(stats: np.ndarray, main: int, label: int) -> bool:
    """Whether a short loose stroke is wholly to the left or right of its letter: a comma, or the start of the next one."""
    left, _, wide, high, _ = stats[main]
    x, _, own_wide, own_high, _ = stats[label]
    return own_high < 0.5 * high and (x >= left + wide or x + own_wide <= left)


def joint_at_seam(owner: np.ndarray, path: np.ndarray, left_letter: int, stroke: float) -> tuple[Joint | None, bool]:
    """The connecting stroke between two letters, and whether the cut through it is usable."""
    rows = np.arange(len(path))
    inside = (path > 0) & (path < owner.shape[1])
    touches = np.zeros(len(path), bool)
    # The path moves aside by one column at most, so the neighbours of a cut are at most two columns away.
    for shift in (0, 1):
        before = np.clip(path - 1 - shift, 0, owner.shape[1] - 1)
        after = np.clip(path + shift, 0, owner.shape[1] - 1)
        touches |= inside & (owner[rows, before] == left_letter) & (owner[rows, after] == left_letter + 1)
    hit = np.flatnonzero(touches)
    if not len(hit):
        return None, True
    runs = runs_of(hit)
    run = max(runs, key=len)
    joint = Joint(int(np.median(path[run])), int(run[0]), int(run[-1]) + 1)
    return joint, len(runs) == 1 and len(run) <= TALLEST_JOINT * stroke
