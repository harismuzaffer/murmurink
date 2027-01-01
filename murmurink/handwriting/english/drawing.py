"""Write English words with a hand's samples."""
import random
import unicodedata
import zlib

import numpy as np

from murmurink.handwriting.drawing import KEPT_PATHS, Drawing, Placed, gap, join, joint_cost, left_of, paste, vary
from murmurink.handwriting.english.pages import lean
from murmurink.handwriting.english.samples import LONGEST, EnglishHand
from murmurink.handwriting.samples import Repair, Sample

STUB = 0.7  # cost of a connecting stroke that meets no other
STUB_ROOM = 0.6
LEAST_ROOM = 0.7  # between letters that are not joined, in pen widths
# What people do not write differently by hand.
PLAIN = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"})


def clean(word: str) -> str:
    """The characters that are drawn. Unfolds ligatures and turns curly quotes into the plain ones of the samples."""
    text = unicodedata.normalize("NFKC", word).translate(PLAIN)
    return "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Cf") and not c.isspace())


def draw_word(hand: EnglishHand, word: str, seed: int, repair: Repair | None = None, practising: bool = False) -> Drawing:
    """Draw a word, mirrored and without its slant. The same word and seed always give the same ink.

    `practising` spreads the use evenly over all samples, so that the reader can test each of them.
    """
    text = clean(word)
    if not text:
        raise ValueError("There is nothing to draw in this word")
    rng = random.Random(zlib.crc32(f"{text}|{seed}".encode()))
    samples = choose_samples(hand, text, rng, repair or hand.repairs.get(text) or Repair(), practising)
    groups = [[samples[0]]]
    for before, after in zip(samples, samples[1:]):
        if before.exit and after.entry:
            groups[-1].append(after)
        else:
            groups.append([after])
    placed = []
    for number, group in enumerate(groups):
        ink, base, _ = join(group, hand.stroke)
        ink, base, _ = vary(ink, base, rng)
        x = 0
        if placed:
            # A connecting stroke that meets no other fills a part of the room.
            has_stub = groups[number - 1][-1].exit or group[0].entry
            room = max(gap(hand, "letter", rng), LEAST_ROOM * hand.stroke) * (STUB_ROOM if has_stub else 1)
            x = left_of(placed[-1], ink, base, room, hand.stroke)
        placed.append(Placed(ink, x, base))
    return Drawing(*paste(placed), samples)


def choose_samples(hand: EnglishHand, text: str, rng: random.Random, repair: Repair, practising: bool) -> list[Sample]:
    """Cheapest way to cover the word: few pieces, usual samples, connecting strokes that fit (dynamic programming)."""
    paths = [[] for _ in range(len(text) + 1)]  # per position: (cost, last sample, path before it)
    paths[0] = [(0.0, None, None)]
    avoided = {id(sample) for sample in repair.samples}
    for start in range(len(text)):
        for end in range(start + 1, min(len(text), start + LONGEST) + 1):
            for sample in hand.options(text[start:end]):
                own = 1.0 + sample.cost + rng.uniform(0, 0.7)
                if practising:  # every sample has its turn
                    own += 1.5 * len(sample.tests)
                if id(sample) in avoided:
                    own += 5.0
                own += STUB * ((start == 0 and sample.entry is not None) + (end == len(text) and sample.exit is not None))
                paths[end].append(min(((path[0] + own + meeting(path[1], sample, hand), sample, path)
                                       for path in paths[start]), key=lambda path: path[0]))
        paths[start + 1] = sorted(paths[start + 1], key=lambda path: path[0])[:KEPT_PATHS]
    chosen = []
    _, sample, before = paths[-1][0]
    while sample is not None:
        chosen.append(sample)
        _, sample, before = before
    return chosen[::-1]


def meeting(before: Sample | None, after: Sample, hand: EnglishHand) -> float:
    """How badly two neighbours fit."""
    if before is None:
        return 0.0
    if (before.exit is None) != (after.entry is None):
        return STUB
    if before.exit is None:
        return 0.8 * hand.joined  # lifting the pen is unusual for somebody who joins letters
    return joint_cost(before, after, hand.stroke)


def upright(ink: np.ndarray) -> np.ndarray:
    """A mirrored drawing the right way round, as the reader sees it."""
    return np.ascontiguousarray(ink[:, ::-1])


def as_written(ink: np.ndarray, slant: float) -> np.ndarray:
    """A mirrored drawing the right way round, with the slant of the hand."""
    return lean(upright(ink), slant)
