"""Urdu letters that a page does not have, built from strokes of the same hand.

Most Urdu letters are an Arabic body with other marks, and `letters.py` describes those. Here are the marks that may be missing
(the small tah, the hook of he), the letters whose body must be put together (ک گ ھ), and what an Arabic page can give.
"""
import math
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from murmurink.handwriting.base_font import redraw
from murmurink.handwriting.cutting import INK, Line
from murmurink.handwriting.letters import Letter
from murmurink.handwriting.samples import Hand, Mark, Sample, with_mark

PRACTICE_LETTERS = "ابپتٹثجچحخدڈذرڑزسشصضطظعغفقکگلمنہویھ"
PRACTICE_ENDINGS = ["", "", "ے", "ں", "ی"]
PRACTICE_LINES = 160  # twice as many as for Arabic: there are more letters, and more of their cuts are bad
COMMON_WORDS = Path(__file__).with_name("common_words_urdu.txt").read_text("utf-8").split()
SMALL_TAH = 0.42  # of the size of a normal tah
BUILT_COST = 0.8  # like a letter made from another letter's body
KAF_BOWL = 0.55  # width of the bowl of a last kaf, of the width of a ba
ENOUGH = 2  # samples of the writer's own; then nothing is built
MOST_BUILT = 3
TOO_HIGH = 1.5  # times the usual height of a letter
SURE = 0.9  # probability of a letter that was read without knowing the text
AFTER_ROUND_KAF = ("ا", "ل", "لا")
REFUSED = 9.0  # cost of a cut that is not used


def doubt_cuts(lines: list[Line], hand: Hand) -> None:
    """Refuse cuts that left a letter much higher than it is, which is ink of its neighbour.

    Urdu letters often stand on top of each other, as in لی. No upright cut can part those, but they are good samples together.
    So is کا, where many people write the kaf as a loop that is a kaf only before an alef or lam.
    """
    for line in lines:
        for group in line.groups:
            for k, piece in enumerate(group.pieces):
                if k and piece.letter.text in AFTER_ROUND_KAF and group.pieces[k - 1].letter.text in "کگ":
                    piece.right_cost = group.pieces[k - 1].left_cost = REFUSED
                    continue
                shape = hand.font.body(piece.letter) if piece.letter.is_arabic else None
                rows = np.flatnonzero((group.owner == k + 1).any(1))
                if not shape or not len(rows) or rows[-1] - rows[0] < TOO_HIGH * shape[1] * hand.font_size[1] + hand.stroke:
                    continue
                if piece.letter.joined_right:
                    piece.right_cost = group.pieces[k - 1].left_cost = REFUSED
                if piece.letter.joined_left:
                    piece.left_cost = group.pieces[k + 1].right_cost = REFUSED


def doubt_names(lines: list[Line]) -> None:
    """Refuse letters whose name the reader guessed and is not sure of, as they would be drawn for the wrong letter.

    On nine photographed pages without a text it misread one letter in ten, but only one in thirty of those it was sure of.
    """
    for line in lines:
        if line.text_is_guessed:
            for piece in (piece for group in line.groups for piece in group.pieces):
                piece.misnamed = piece.misnamed or piece.certainty < math.log(SURE)


def from_arabic(letter: Letter) -> Letter | None:
    """The Urdu letter that is written with the same ink, or None. Dots of a last ya and the small kaf inside ك are not Urdu."""
    text = letter.text
    if text in "كي":
        text = {"ك": "ک", "ي": "ی"}[text] if letter.joined_left else ""
    elif text == "ه":
        text = "ھ" if letter.joined_left else "ہ"
    elif text in "إٱ" or text in ("لإ", "لٱ"):
        text = ""
    else:
        text = {"ى": "ی", "ة": "ۃ"}.get(text, text)
    return replace(letter, text=text) if text else None


def as_urdu(samples: list[Sample]) -> list[Sample]:
    """The samples of an Arabic page that can stand in Urdu text, with their Urdu names."""
    found = []
    for sample in samples:
        letters = tuple(from_arabic(letter) for letter in sample.letters)
        if all(letters):
            found.append(replace(sample, letters=letters))
    return found


def add_built(hand: Hand, families: dict, marks: dict) -> None:
    """Build the letters of which the page has too few samples. The base font stays the last resort for each of them."""
    def bodies(text, right, left):
        some = families.get((Letter(text, right, left),), [])
        return sorted(some, key=lambda sample: sample.cost)[:MOST_BUILT]

    lone_tah = bodies("ط", False, False) or bodies("ط", True, False) or bodies("ط", False, True)
    drawn_tah = small_tah(lone_tah[0] if lone_tah else hand.font_sample(Letter("ط", False, False)), hand.stroke)
    for text, body in {"ٹ": "ب", "ڈ": "د", "ڑ": "ر"}.items():
        for right, left in ((False, False), (True, False), (False, True), (True, True)):
            letter = Letter(text, right, left)
            put(hand, letter, [with_mark(own, letter, marks.get("tah") or [drawn_tah], hand.stroke) for own in bodies(body, right, left)])
    hook = marks.get("hook") or [Mark(hook_ink(hand.stroke), gap=0.8 * hand.stroke, shift=0.0, side="below")]
    for right in (False, True):
        he = Letter("ہ", right, True)
        put(hand, he, [with_mark(tooth, he, hook, hand.stroke) for tooth in bodies("ب", right, True)])
        starts = bodies("ک", right, True)
        whole = bodies("ک", right, False) or [open_kaf(start, end, Letter("ک", right, False), hand)
                                              for start, end in zip(starts, bodies("ب", True, False))]
        put(hand, Letter("ک", right, False), whole)
        for left, kafs in ((True, starts), (False, whole)):
            put(hand, Letter("گ", right, left), [second_bar(kaf, Letter("گ", right, left), hand.stroke) for kaf in kafs])
        for left in (False, True):  # it looks the same wherever it stands
            put(hand, Letter("ھ", right, left), [two_eyed(own, Letter("ھ", right, left), hand) for own in bodies("ھ", False, True)])


def put(hand: Hand, letter: Letter, built: list[Sample | None]) -> None:
    """Offer built samples beside what the page itself gave."""
    some = hand.samples.get((letter,))
    if some is None:
        return  # no such form: ڈ never joins the letter after it
    if sum(not sample.from_font for sample in some) < ENOUGH:
        some += [replace(sample, cost=sample.cost + BUILT_COST, tests=[]) for sample in built if sample]


def small_tah(tah: Sample, stroke: float) -> Mark:
    """The writer's own tah, made small but drawn with the full pen."""
    solid = (tah.ink > INK).astype(np.uint8)
    ink, _ = redraw(solid, int(tah.base), SMALL_TAH, SMALL_TAH, 0.85 * stroke)
    return Mark(ink, gap=0.7 * stroke, shift=0.0, side="above")


def hook_ink(stroke: float) -> np.ndarray:
    """The little comma under a joined he."""
    size = max(8, round(4 * stroke))
    big = np.zeros((size * 4, size * 4), np.uint8)
    curve = np.array([(0.60, 0.20), (0.40, 0.28), (0.42, 0.45), (0.60, 0.50), (0.58, 0.68), (0.38, 0.84)]) * size * 4
    cv2.polylines(big, [curve.astype(np.int32)], False, 255, max(1, round(3.4 * stroke)))
    return cv2.resize(big, (size, size), interpolation=cv2.INTER_AREA).astype(np.float32) / 255


def two_eyed(own: Sample, letter: Letter, hand: Hand) -> Sample:
    """The he with two eyes from the start of a group, which may now also stand after a letter or at the end."""
    joint = (own.base - hand.stroke, own.base)
    return replace(own, letters=(letter,), entry=joint if letter.joined_right else None,
                   exit=own.exit if letter.joined_left else None)


def open_kaf(start: Sample, end: Sample, letter: Letter, hand: Hand) -> Sample:
    """Urdu writes the last kaf like the first, with a bowl after it. A whole ba would be too wide and read as a ya."""
    from murmurink.handwriting.drawing import join  # drawing imports letters and samples too
    narrow = max(3, round(end.ink.shape[1] * KAF_BOWL))
    end = replace(end, ink=cv2.resize(end.ink, (narrow, end.ink.shape[0]), interpolation=cv2.INTER_AREA),
                  right_pad=round(end.right_pad * KAF_BOWL), left_pad=round(end.left_pad * KAF_BOWL))
    ink, base, moves = join([start, end], hand.stroke)
    down = moves[0][1, 2]
    entry = tuple(edge + down for edge in start.entry) if start.entry else None
    return Sample((letter,), ink, base, entry=entry, right_pad=start.right_pad, cost=(start.cost + end.cost) / 2)


def second_bar(kaf: Sample, letter: Letter, stroke: float) -> Sample:
    """Copy the upper end of the kaf's arm a little above it: that is the bar which makes a gaf."""
    rows = np.flatnonzero((kaf.ink > INK).any(1))
    arm = kaf.ink[rows[0]:rows[0] + max(3, int(0.38 * (rows[-1] - rows[0])))]
    up = round(2.4 * stroke)
    room = max(0, up - int(rows[0]))
    ink = np.pad(kaf.ink, ((room, 0), (0, 0)))
    spot = ink[rows[0] + room - up:][:len(arm)]
    np.maximum(spot, arm, out=spot)

    def moved(edge):
        return (edge[0] + room, edge[1] + room) if edge else None
    return replace(kaf, letters=(letter,), ink=ink, base=kaf.base + room, entry=moved(kaf.entry), exit=moved(kaf.exit))
