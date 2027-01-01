"""Learn a hand from written pages whose text is known."""
import math
import random
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from murmurink.handwriting import PageProblem, urdu
from murmurink.handwriting.base_font import BaseFont
from murmurink.handwriting.cutting import INK, Found, Group, Line, cut_line, has_arm
from murmurink.handwriting.drawing import Drawing, Placed, draw_word, gap, left_of, paste
from murmurink.handwriting.letters import MIRRORED, Letter, clean, every_form, split_groups
from murmurink.handwriting.memory import give_back, return_large_blocks
from murmurink.handwriting.page import InkPage, guess_line_counts, line_centres, read_page, split_lines, straighten
from murmurink.handwriting.reader import Reader, best_path
from murmurink.handwriting.samples import Hand, Mark, Repair, Sample, group_by_letters, joint_at, side_gap, with_mark
from murmurink.handwriting.urdu_reader import UrduReader

MIN_STROKE = 1.8  # thinner strokes mean that the picture has too few pixels
MAX_INK_SHARE = 0.25  # no written page is covered by this much ink
# Share of letters that the reader reads differently from the given text. Measured on 40 pages with a
# guessed line count: 0.03 to 0.38 for the right text (one 0.55, one 0.81), 0.75 or more for any other.
GOOD_READING = 0.25  # no other line count needs a try
GOOD_URDU_READING = 0.10  # its reader makes more mistakes, so one missed line of eight does not stand out
WRONG_TEXT = 0.65
# Doubt is how unsure the reader is of the letters it sees, 0 for certain. Measured on 14 pages of 7 writers:
# 0.06 to 0.12 the right way up, at least 0.21 when turned. Photos of other things gave fewer than 30 letters or 0.8.
CLEAR_PAGE = 0.17  # certainly the right way up
# Above this doubt, more line counts are tried. Measured on 66 pages: on 28 with a wrong first guess, misread letters
# fell from 48% to 27%, and on 38 others from 13.9% to 12.7%. Pages with harakat have a doubt of up to 0.11.
CLEAR_COUNT = 0.12
SURE_COUNT = 0.10  # ends the search
MUCH_CLEARER = 0.02  # another count must be this much better: lines cut in half can read about as clearly as whole ones
TIE = 0.005  # a smaller difference says nothing, and the first guess is right more often than the others
MISSED_LETTERS = 0.05  # doubt added for missed letters: two lines taken for one can look clear, but give few letters
ONLY_URDU = set("ٹڈڑںےۓگچپھژ")  # not ہ, ک and ی, which the reader also sees in Arabic words
URDU_SHARE = 0.07  # of all letters. Five Urdu pages had 12 to 17%, eight modern Arabic ones up to 4%
GUESSWORK = -2.0  # usual certainty (a logarithm) of its letters. Arabic pages had -0.04, Urdu ones -0.1, English ones -4.8 or less
UNREADABLE = 0.30
FEWEST_LETTERS = 30
VOWEL_MARKS = 0.05  # harakat per letter; more than the odd shadda or tanwin of ordinary writing
LEARNABLE = {("ar", "ar"), ("ur", "ur"), ("ar", "ur")}  # language of the page, what the hand writes
MAX_CUT_COST = 1.1  # above this the cut does not go through a clean joining stroke
FAMILY = 4  # letters needed to tell which size is usual
MAX_SAMPLES = 8  # per letter form
BORROWED_COST = 0.8  # a letter made from another letter's body
UNTESTED_COST = 1.0
LOST = -2.5  # a letter read with less certainty than this is missing or wrong
PRACTICE_LINES, PRACTICE_WORDS = 80, 8
REPAIR_TRIES = 4
WORDS_PER_LINE = 4  # reading single words would mostly read empty paper
PRACTICE_LETTERS = "ابتثجحخدذرزسشصضطظعغفقكلمنهويأإؤئ"
# Letters whose lowest point is on the writing line, whatever the hand.
SITTING = set("ابتثفكهطظدذ")
COMMON_WORDS = Path(__file__).with_name("common_words.txt").read_text("utf-8").split()

Progress = Callable[[float], None]


def reader_for(language: str) -> Reader:
    """The reader that knows the letters of this language."""
    return UrduReader() if language == "ur" else Reader()


def learn_hand(pages: list[np.ndarray], texts: list[str], progress: Progress, language: str = "ar",
               writes: str | None = None) -> Hand:
    """Learn from greyscale pages. Raises PageProblem when a page cannot be used.

    `language` is that of the pages, "ar" or "ur". `writes` is what the hand will write, if it is another one:
    a page in Arabic can also give a hand for Urdu.

    A page with an empty text is read by the reader itself. It misreads some letters, but shapes that it
    cannot read back as the letter they were taken for are dropped later, in `practise`.
    """
    return_large_blocks()
    writes = writes or language
    if (language, writes) not in LEARNABLE:
        raise ValueError(f"A page in {language!r} cannot teach how to write {writes!r}")
    reader, font = reader_for(language), BaseFont()
    progress(0.02)
    lines, ink_pages = [], []
    for number, (page, text) in enumerate(zip(pages, texts, strict=True), start=1):
        try:
            done = 0.02 + 0.28 * (number - 1) / len(pages)
            ink_page, page_lines = take_apart(page, text, reader, font, lambda: progress(done), language)
        except PageProblem as problem:
            raise PageProblem(problem.code, number) from problem
        ink_page.ink = np.empty((0, 0), np.float32)  # large, and only the measurements are needed from here on
        ink_pages.append(ink_page)
        lines += page_lines
        reader.give_back_memory()  # cleaning the next page needs much memory, but not the reader
        give_back()
        progress(0.02 + 0.28 * number / len(pages))
    hand = make_hand(lines, ink_pages, font, language, writes)
    lines.clear()
    if writes != language:
        reader = reader_for(writes)
    practise(hand, reader, lambda done: progress(0.3 + 0.4 * done))
    repair_words(hand, reader, urdu.COMMON_WORDS if writes == "ur" else COMMON_WORDS, lambda done: progress(0.7 + 0.3 * done))
    progress(1.0)
    return hand


# ---------- from page to lines ----------
@dataclass
class Layout:
    """One way to split a page into written lines."""

    lines: list[np.ndarray]
    scores: list[np.ndarray]  # what the reader sees in each line, from right to left
    steps: list[float]  # columns of the line for each row of its scores
    pitch: float  # distance between lines
    misread: float = 1.0  # share of letters that differ from the text
    texts: list[str] = field(default_factory=list)  # the words on each line


class Splitter:
    """Splits one page into different numbers of lines and reads them. A line that was read before is not read again."""

    def __init__(self, reader: Reader, still_wanted: Callable[[], None], language: str = "ar"):
        self.reader = reader
        self.language = language
        self.still_wanted = still_wanted
        self.known = {}  # line: its scores and columns per step

    def split(self, ink: np.ndarray, count: int) -> Layout:
        """Split a page into this many lines, or fewer if some are empty."""
        centres = line_centres(ink, count)
        pitch = float(np.median(np.diff(centres))) if len(centres) > 1 else float(ink.shape[0])
        lines = split_lines(ink, centres)
        read = [self.read(line) for line in lines]
        return Layout(lines, [scores[::-1] for scores, _ in read], [step for _, step in read], pitch)

    def read(self, line: np.ndarray) -> tuple[np.ndarray, float]:
        """The reader's scores for a line, from left to right."""
        key = line.shape, hash(line.tobytes())
        if key not in self.known:
            self.still_wanted()
            self.known[key] = self.reader.scores(line)
        return self.known[key]


def take_apart(grey: np.ndarray, text: str, reader: Reader, font: BaseFont,
               still_wanted: Callable[[], None] = lambda: None, language: str = "ar") -> tuple[InkPage, list[Line]]:
    """Read one page and cut its lines into letters. `still_wanted` is called often and may raise to cancel."""
    text = "\n".join(" ".join(clean(line, language).split()) for line in text.splitlines() if line.strip())
    page, layout = (find_layout(grey, text, reader, still_wanted, language) if text
                    else read_layout(grey, reader, still_wanted, language))
    page.line_height = layout.pitch
    read = "".join(map(reader.read, layout.scores))
    if language == "ur" and not text and not looks_urdu(read):
        raise PageProblem("unreadable_page")
    vowel_marks = has_vowel_marks(read)
    lines = []
    for ink, words, scores, step in zip(layout.lines, layout.texts, layout.scores, layout.steps):
        if words:
            still_wanted()
            found = reader.locate(scores[::-1], step, words)
            lines.append(cut_line(ink, words, found, page.stroke, font, vowel_marks, language))
            lines[-1].text_is_guessed = not text
            lines[-1].pack()
    if not any(line.groups for line in lines) or not text and is_guesswork(lines):
        raise PageProblem("text_mismatch" if text else "unreadable_page")
    return page, lines


def looks_urdu(read: str) -> bool:
    """Whether a page has enough of the letters that Arabic lacks. The reader for Urdu can read an Arabic page quite clearly."""
    letters = [letter for letter in read if letter.isalpha()]
    return sum(letter in ONLY_URDU for letter in letters) >= URDU_SHARE * len(letters)


def is_guesswork(lines: list[Line]) -> bool:
    """Whether hardly any letter can be found again where it was read, as on a page in Latin letters."""
    return float(np.mean([piece.certainty for line in lines for group in line.groups for piece in group.pieces])) < GUESSWORK


def has_vowel_marks(read: str) -> bool:
    """Whether the page is written with harakat, judged by what the reader sees."""
    marks = sum(unicodedata.category(letter) == "Mn" for letter in read)
    return marks > VOWEL_MARKS * sum(map(str.isalpha, read))


def clean_page(grey: np.ndarray) -> InkPage:
    """The ink of a page. Refuses pictures that cannot be handwriting before spending time on them."""
    page = read_page(grey)
    give_back()  # the work on the picture leaves holes behind
    if page is None:
        raise PageProblem("blank_page")
    if (page.ink > INK).mean() > MAX_INK_SHARE:
        raise PageProblem("not_handwriting")
    if page.stroke < MIN_STROKE:
        raise PageProblem("picture_too_small")
    return page


def turned(ink: np.ndarray, quarter_turns: int) -> np.ndarray:
    """The page turned to the left, for photos that were taken sideways."""
    return straighten(np.ascontiguousarray(np.rot90(ink, quarter_turns))) if quarter_turns else ink


def find_layout(grey: np.ndarray, text: str, reader: Reader,
                still_wanted: Callable[[], None] = lambda: None, language: str = "ar") -> tuple[InkPage, Layout]:
    """Find the lines of the page and the words on each, turning a sideways page if needed."""
    page = clean_page(grey)
    upright, splitter = page.ink, Splitter(reader, still_wanted, language)
    for quarter_turns in (0, 1, 3, 2):
        page.ink = turned(upright, quarter_turns)
        guess = guess_line_counts(page.ink)[0]
        # Trying other line counts on a turned page as well would only make a refusal slower.
        # The usual mistakes of the guess are one line more or less, or two lines taken for one.
        nearby = [text.count("\n") + 1, guess + 1, max(1, guess - 1), 2 * guess]
        counts = [guess] if quarter_turns else [guess, *nearby]
        layout = lay_out(page.ink, text, splitter, counts, GOOD_URDU_READING if language == "ur" else GOOD_READING)
        if layout and layout.misread < WRONG_TEXT:
            layout.texts = break_into_lines(layout.scores, text.split(), reader)
            return page, layout
    raise PageProblem("text_mismatch")


@dataclass
class Reading:
    """A page read without knowing its text."""

    doubt: float
    letters: int
    quarter_turns: int
    layout: Layout


def read_layout(grey: np.ndarray, reader: Reader,
                still_wanted: Callable[[], None] = lambda: None, language: str = "ar") -> tuple[InkPage, Layout]:
    """Find the lines of the page and read the words on each, turning a sideways page if needed."""
    page = clean_page(grey)
    splitter, best, doubts = Splitter(reader, still_wanted, language), None, {}
    for quarter_turns in (0, 1, 3, 2):
        ink = turned(page.ink, quarter_turns)
        found = read_with_counts(ink, quarter_turns, around(guess_line_counts(ink)[0]), splitter)
        doubts[quarter_turns] = found.doubt if found else math.inf
        if found and found.doubt < UNREADABLE and is_latin(found.layout.texts):
            raise PageProblem("unreadable_page")  # at once: trying other line counts on it took minutes
        best = clearer(best, found)
        if best and best.doubt < CLEAR_PAGE:
            break
    if best is None or best.doubt > CLEAR_COUNT:
        # The guess was probably wrong. Without a clear reading, the direction is not certain either.
        is_right_way_up = best and best.doubt < CLEAR_PAGE
        directions = [best.quarter_turns] if is_right_way_up else sorted(sorted(doubts, key=doubts.get)[:2])
        other = None
        for quarter_turns in directions:  # upright first, if it is one of them
            other = clearer(other, read_with_other_counts(turned(page.ink, quarter_turns), quarter_turns, splitter))
            if other and other.doubt < SURE_COUNT:
                break
        if best is None or other and other.doubt < best.doubt - MUCH_CLEARER:
            best = other
    if best is None or best.doubt > UNREADABLE:
        raise PageProblem("unreadable_page")
    page.ink = turned(page.ink, best.quarter_turns)
    return page, best.layout


def is_latin(texts: list[str]) -> bool:
    """Whether most letters are Latin. The readers know those too, and see hardly any in Arabic and Urdu, even sideways."""
    letters = [letter for letter in "".join(texts) if letter.isalpha()]
    return sum(letter.isascii() for letter in letters) > len(letters) / 2


def read_with_other_counts(ink: np.ndarray, quarter_turns: int, splitter: Splitter) -> Reading | None:
    """Read a page again when its lines were probably counted wrongly."""
    guess, *others = guess_line_counts(ink)
    best = None
    for count in (*others[:2], 2 * guess):  # the guess likes to take two lines for one
        best = clearer(best, read_with_counts(ink, quarter_turns, around(count), splitter))
        if best and best.doubt < SURE_COUNT:
            break
    return best


def around(count: int) -> list[int]:
    """A guessed number of lines and its neighbours: the guess is often one line off."""
    return [count, count + 1, max(1, count - 1)]


def clearer(first: Reading | None, second: Reading | None) -> Reading | None:
    """The better one of two readings of a page. The first one wins a tie."""
    if first is None or second is None:
        return first or second
    most = max(first.letters, second.letters)
    cost, other_cost = (some.doubt + MISSED_LETTERS * (1 - some.letters / most) for some in (first, second))
    return second if other_cost < cost - TIE else first


def read_with_counts(ink: np.ndarray, quarter_turns: int, counts: list[int], splitter: Splitter) -> Reading | None:
    """Split a page into each of these numbers of lines and keep the best reading, if any has enough letters."""
    best = None
    for count in dict.fromkeys(counts):
        layout, doubt = read_lines(ink, count, splitter)
        letters = sum(letter.isalpha() for words in layout.texts for letter in words)
        if letters >= FEWEST_LETTERS:
            best = clearer(best, Reading(doubt, letters, quarter_turns, layout))
        if quarter_turns and doubt > UNREADABLE:
            break  # other line counts will not help in a wrong direction, and make a refusal slower
    return best


def read_lines(ink: np.ndarray, count: int, splitter: Splitter) -> tuple[Layout, float]:
    """Split a page into this many lines and read them. Also returns the reader's doubt."""
    layout = splitter.split(ink, count)
    texts = [" ".join(clean(splitter.reader.read(some), splitter.language).split()) for some in layout.scores]
    # A printed heading or a drawing between the lines is not learned.
    layout.texts = [text if doubt_of([some]) < UNREADABLE else "" for text, some in zip(texts, layout.scores)]
    return layout, doubt_of(layout.scores)


def doubt_of(scores: list[np.ndarray]) -> float:
    """How unsure the reader is of the letters it sees."""
    # Steps where the best guess is "no letter" say nothing about how well the letters are read.
    letters = [some.max(1)[some.argmax(1) != 0] for some in scores]
    return -float(np.concatenate(letters).mean()) if any(map(len, letters)) else math.inf


def lay_out(ink: np.ndarray, text: str, splitter: Splitter, counts: list[int], good: float = GOOD_READING) -> Layout | None:
    """Try line counts and keep the one whose lines read most like the text."""
    wanted, best = "".join(text.split()), None
    for count in dict.fromkeys(counts):
        layout = splitter.split(ink, count)
        read = "".join("".join(map(splitter.reader.read, layout.scores)).split())
        layout.misread = edit_distance(read, wanted) / max(len(read), len(wanted), 1)
        if layout.lines and (best is None or layout.misread < best.misread):
            best = layout
        if best and best.misread < good:
            break
    return best


def edit_distance(first: str, second: str) -> int:
    """Fewest letters to add, drop or change to turn one text into the other."""
    letters, places = np.array([ord(c) for c in second], int), np.arange(len(second) + 1)
    row = places
    for count, letter in enumerate(first, start=1):
        change = np.minimum(row[1:] + 1, row[:-1] + (letters != ord(letter)))
        row = np.concatenate(([count], change))
        # Dropping letters one after the other costs one each.
        row = np.minimum.accumulate(row - places) + places
    return int(row[-1])


def break_into_lines(scores: list[np.ndarray], words: list[str], reader: Reader) -> list[str]:
    """Split the words over the written lines, so that nobody has to type line breaks.

    The scores run from right to left, which puts their steps in the order of the text. One
    alignment over all lines then shows where each line ends.
    """
    # The numbers run left to right on paper, so they are reversed to match the reversed steps.
    flat = " ".join(word[::-1] if word.isdigit() else word for word in words)
    if sum(len(part) for part in scores) < len(flat):
        raise PageProblem("text_mismatch")  # fewer steps than letters
    spans, _ = best_path(np.concatenate(scores), reader.characters(flat))
    ends = np.cumsum([len(part) for part in scores])
    on_line, position = [[] for _ in scores], 0
    for word in words:
        middle = np.median([np.mean(spans[position + k]) for k in range(len(word))])
        on_line[min(int(np.searchsorted(ends, middle, "right")), len(scores) - 1)].append(word)
        position += len(word) + 1
    return [" ".join(some) for some in on_line]


# ---------- from lines to samples ----------
def make_hand(lines: list[Line], pages: list[InkPage], font: BaseFont, language: str = "ar", writes: str = "ar") -> Hand:
    """Collect samples of every letter form, with a first guess of how good each one is."""
    size = letter_size(lines, font)
    sways = [level_baseline(line, font, size[1]) for line in lines]
    stroke, darkness, line_height = np.median([(p.stroke, p.darkness, p.line_height) for p in pages], 0).tolist()
    hand = Hand(stroke, line_height, darkness, font_size=size, gaps=measure_gaps(lines), samples={},
                sway=min(float(np.median(sways)), stroke), font=font, language=writes)
    leave_out_misnamed(lines)
    if language == "ur":
        urdu.doubt_cuts(lines, hand)
        urdu.doubt_names(lines)
    own, bodies, marks = [], [], defaultdict(list)
    for line in map(Line.unpacked, lines):
        for group in line.groups:
            collect(*line.around(group), own, bodies, marks)
    for kind, some in marks.items():
        typical = np.median([m.ink.sum() for m in some])
        marks[kind] = sorted(some, key=lambda m: abs(m.ink.sum() - typical))[:MAX_SAMPLES]
    if writes != language:
        own, bodies = urdu.as_urdu(own), urdu.as_urdu(bodies)
    own, families = (group_by_letters(s for s in some if not is_unclear(s, hand)) for some in (own, bodies))
    for letters, some in [*own.items(), *families.items()]:
        rate(some, letters[0] if len(letters) == 1 else None, hand)
    hand.samples = {letters: best_of(some) for letters, some in own.items()}
    fill_in(hand, families, marks)
    return hand


def leave_out_misnamed(lines: list[Line]) -> None:
    """Mark letters of a very different size than most of their family, so that they are not learned.

    When a page is read without its text, the reader can overlook a letter or invent one, so that the
    wrong ink gets the name. It makes the same mistake when it checks the sample later.
    """
    sizes, places = defaultdict(list), []
    for line in lines:
        for group in line.groups:
            for k, piece in enumerate(group.pieces):
                box, letter = bounds(group.owner == k + 1), piece.letter
                if box and (letter.text in "کگ" or line.text_is_guessed and letter.text == "ك" and has_arm(letter)):
                    piece.misnamed = not shows_arm(group.owner == k + 1, line.stroke)
                if box and letter.is_arabic and len(letter.text) == 1:
                    key = (letter.family, letter.joined_right, letter.joined_left)
                    sizes[key].append((box[3] - box[2], box[1] - box[0]))
                    if line.text_is_guessed:
                        places.append((key, piece, sizes[key][-1]))
    for key, piece, size in places:
        if len(sizes[key]) >= FAMILY:
            wide, high = np.abs(np.log(np.array(size) / np.median(sizes[key], 0)))
            # Joining strokes and quick writing change the width a lot, but the height only a little.
            if wide > math.log(2.5) or high > math.log(1.7):
                piece.misnamed = True


def shows_arm(mask: np.ndarray, stroke: float) -> bool:
    """Whether the upper part of a letter is wider than the stem of a lam, which a kaf without its arm looks like."""
    top, bottom, _, _ = bounds(mask)
    _, _, left, right = bounds(mask[top:top + max(1, int(0.4 * (bottom - top)))])
    return right - left > 3.3 * stroke


def letter_size(lines: list[Line], font: BaseFont) -> tuple[float, float]:
    """Usual width and height of the writer's letters relative to the base font."""
    sizes = defaultdict(list)
    for line in lines:
        for group in line.groups:
            for k, piece in enumerate(group.pieces):
                box = bounds(group.owner == k + 1)
                if box and piece.letter.is_arabic and len(piece.letter.text) == 1:
                    top, bottom, left, right = box
                    sizes[piece.letter].append((right - left, bottom - top))
    ratios = [np.median(some, 0) / font.body(letter)[:2] for letter, some in sizes.items() if font.body(letter)]
    if not ratios:
        raise PageProblem("text_mismatch")
    wide, tall = np.median(ratios, 0)
    return float(wide), float(tall)


def bounds(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    """Top, bottom, left and right of the marked pixels; the ends are exclusive."""
    rows, columns = np.flatnonzero(mask.any(1)), np.flatnonzero(mask.any(0))
    if len(rows) == 0:
        return None
    return int(rows[0]), int(rows[-1]) + 1, int(columns[0]), int(columns[-1]) + 1


def level_baseline(line: Line, font: BaseFont, tall: float) -> float:
    """Move the writing line to where the letters that sit on it really end. Returns how much it sways.

    The first estimate is a gentle curve. It is off near the ends of a sloping line, which would later
    make letters float.
    """
    places, errors = [], []
    for group in line.groups:
        for k, piece in enumerate(group.pieces):
            if piece.letter.text not in SITTING or (piece.letter.text in "بتثفك" and not piece.letter.joined_left):
                continue
            box = bounds(group.owner == k + 1)
            if box:
                _, bottom, left, right = box
                places.append((left + right) / 2)
                errors.append(bottom - 1 - line.baseline_at(places[-1]) - font.body(piece.letter)[2] * tall)
    if len(places) < 4:
        return 0.0
    order = np.argsort(places)
    places, errors = np.array(places)[order], np.array(errors)[order]
    # The median of the neighbours ignores a letter that was cut or read wrongly.
    local = [np.median(errors[max(0, i - 2):i + 3]) for i in range(len(errors))]
    line.baseline = line.baseline + np.interp(np.arange(len(line.baseline)), places, local)
    return float(np.std(local))


def measure_gaps(lines: list[Line]) -> dict[str, list[float]]:
    """Room between neighbouring groups inside a word, and between words."""
    gaps = {"letter": [], "word": []}
    for line in map(Line.unpacked, lines):
        for right, left in zip(line.groups, line.groups[1:]):
            start = max(0, min(right.pieces[-1].left, left.pieces[-1].left) - 2)
            window = line.labels[:, start:max(right.pieces[0].right, left.pieces[0].right) + 2]
            room = side_gap(np.isin(window, right.labels), np.isin(window, left.labels), line.stroke)
            if room is not None and left.word - right.word <= 1:
                gaps["letter" if right.word == left.word else "word"].append(room)
    return gaps


def collect(line: Line, group: Group, own: list[Sample], bodies: list[Sample], marks: dict[str, list[Mark]]) -> None:
    """Take a sample of every run of letters in the group, and the bare body of every letter."""
    count = len(group.pieces)
    for i in range(count):
        for j in range(i, count):
            pieces = group.pieces[i:j + 1]
            if any(p.misnamed for p in pieces):
                continue
            if max(pieces[0].right_cost, pieces[-1].left_cost) > MAX_CUT_COST:
                continue
            # One wrong letter spoils the whole run, so the worst letter counts.
            doubt = max(min(4.0, -p.certainty) for p in pieces)
            cost = 0.3 * (pieces[0].right_cost + pieces[-1].left_cost) + 0.4 * doubt
            if all(p.marks or not p.letter.mark or p.letter.may_lack_mark for p in pieces):
                add(own, take_sample(line, group, i, j, [c for p in pieces for c in p.marks], cost))
            # A dot that touches the body would be carried over to another letter, so skip those bodies.
            if i == j and pieces[0].letter.is_arabic and (pieces[0].marks or not pieces[0].letter.mark):
                body = take_sample(line, group, i, i, [], cost)
                if body:
                    letter = pieces[0].letter
                    body.letters = (Letter(letter.family, letter.joined_right, letter.joined_left),)
                    bodies.append(body)
                    if letter.mark:
                        marks[letter.mark[1]].append(take_mark(line, group, i))


def add(samples: list[Sample], sample: Sample | None) -> None:
    if sample:
        samples.append(sample)


def take_sample(line: Line, group: Group, i: int, j: int, marks: list[int], cost: float) -> Sample | None:
    """Copy the ink of letters i to j of a group. None if the cuts are not usable."""
    first, last = group.pieces[i], group.pieces[j]
    body = (group.owner > i) & (group.owner <= j + 1)
    others = (group.owner > 0) & ~body
    body_box = bounds(body)
    if body_box is None:
        return None
    # A clean joint severs one stroke. Two mean that the letters are stacked, as in a tall lam-meem,
    # and that a stub of the neighbour is still attached. Such letters are only usable together.
    if last.letter.joined_left and severed(body, others, last.left, last.left - 1) > 1:
        return None
    if first.letter.joined_right and severed(body, others, first.right - 1, first.right) > 1:
        return None
    keep = body | np.isin(line.labels, marks)
    top, bottom, left, right = bounds(keep)
    top, bottom = max(0, top - 2), bottom + 2
    left_edge = last.left if last.letter.joined_left else max(0, body_box[2] - 2)
    right_edge = first.right if first.letter.joined_right else body_box[3] + 2
    left, right = min(left_edge, left), min(line.ink.shape[1], max(right_edge, right))
    right_edge = min(right_edge, right)
    # Take the soft rim of the kept strokes, but no ink of their neighbours.
    rim = cv2.dilate(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    rim &= (line.labels == 0) | keep
    if first.letter.joined_right:
        rim[:, right_edge:] &= keep[:, right_edge:]
    if last.letter.joined_left:
        rim[:, :left_edge] &= keep[:, :left_edge]
    ink = np.where(rim, line.ink, 0)[top:bottom, left:right].astype(np.float32)
    base = line.baseline_at((left_edge + right_edge) / 2) - top
    # An opening bracket is stored by its shape, which is how it is looked up for drawing.
    letters = tuple(Letter(p.letter.text.translate(MIRRORED), p.letter.joined_right, p.letter.joined_left)
                    for p in group.pieces[i:j + 1])
    # Rounded to 256 levels now, so that a saved hand draws exactly the same.
    sample = Sample(letters, (np.round(ink * 255) / 255).astype(np.float32), base, cost=cost,
                    right_pad=int(right - right_edge), left_pad=int(left_edge - left))
    if last.letter.joined_left:
        sample.exit = joint_at(body[top:bottom, left_edge + 1:left_edge + 3], base)
    if first.letter.joined_right:
        start = body[top:bottom, right_edge - 2:right_edge]
        if last.letter.turns_back:  # its tail passes here too; the joint is the stroke that goes on in the letter before
            start = start & cv2.dilate(others[top:bottom, right_edge:right_edge + 1].astype(np.uint8), np.ones((3, 1), np.uint8)).astype(bool)
        sample.entry = joint_at(start, base)
    if (last.letter.joined_left and not sample.exit) or (first.letter.joined_right and not sample.entry):
        return None
    # A steep stroke at the cut is a tall wall that cannot be joined to anything.
    if any(edge and edge[1] - edge[0] > 2.2 * line.stroke for edge in (sample.entry, sample.exit)):
        return None
    return sample


def severed(body: np.ndarray, others: np.ndarray, inside: int, outside: int) -> int:
    """Number of strokes that cross from a sample into its neighbour at the cut."""
    if min(inside, outside) < 0 or max(inside, outside) >= body.shape[1]:
        return 0
    crossing = body[:, inside] & others[:, outside]
    return int((np.diff(np.pad(crossing.astype(np.int8), (1, 0))) == 1).sum())


def take_mark(line: Line, group: Group, k: int) -> Mark:
    """Copy a letter's dots, with their place relative to the letter's body."""
    piece = group.pieces[k]
    ys, xs = np.nonzero(group.owner == k + 1)
    mask = np.isin(line.labels, piece.marks)
    mark_ys, mark_xs = np.nonzero(mask)
    top, left = max(0, mark_ys.min() - 2), max(0, mark_xs.min() - 2)
    rim = (cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & ((line.labels == 0) | mask)
    ink = np.where(rim, line.ink, 0)[top:mark_ys.max() + 3, left:mark_xs.max() + 3].astype(np.float32)
    side = piece.letter.mark[0]
    room = ys.min() - mark_ys.max() if side == "above" else mark_ys.min() - ys.max()
    return Mark((np.round(ink * 255) / 255).astype(np.float32), float(room),
                float(mark_xs.mean() - (xs.min() + xs.max()) / 2), side)


def rate(samples: list[Sample], letter: Letter | None, hand: Hand) -> None:
    """Charge samples of one key for being unusual, or smaller than the letter can be."""
    usual_height, usual_width = np.median([s.ink.shape for s in samples], 0)
    shape = hand.font.body(letter) if letter else None
    lone = letter and not letter.joined_right and not letter.joined_left
    if shape and lone:
        settle(samples, shape[2] * hand.font_size[1], hand.stroke)
    for sample in samples:
        height, width = sample.ink.shape
        sample.cost += abs(np.log(width / usual_width)) + abs(np.log(height / usual_height))
        if shape and letter.is_arabic:
            # A piece far smaller than its letter has probably lost a part to a wrong cut.
            wanted = shape[0] * hand.font_size[0], shape[1] * hand.font_size[1]
            for real, expected in zip((width - sample.left_pad - sample.right_pad, body_height(sample)), wanted):
                sample.cost += 1.5 * max(0.0, float(np.log(expected / max(1, real))) - 0.35)


def body_height(sample: Sample) -> int:
    """Height of the largest stroke, which leaves out the dots."""
    return int(largest_stroke(sample)[3])


def is_unclear(sample: Sample, hand: Hand) -> bool:
    """Whether a single letter lacks its tooth or head, as in quick writing, or is a comma taken for a hamza.

    The reader guesses such a letter from the rest of the word, so its check does not notice.
    """
    if not (sample.ink > INK).any():
        return True  # only the faint edge of a stroke
    letter = sample.letters[0]
    if len(sample.letters) > 1:
        return False
    if letter.text == "ء":
        _, height, reach = hand.font.body(letter)
        _, top, _, own_height, _ = largest_stroke(sample)
        hangs = top + own_height - sample.base > reach * hand.font_size[1] + 1.5 * hand.stroke
        return hangs or own_height < 0.6 * height * hand.font_size[1]
    if not letter.joined_right:
        return False
    if letter.joined_left:
        return letter.family == "ب" and body_height(sample) < 2.2 * hand.stroke
    return letter.family == "ى" and is_bowl(sample, hand.stroke)


def is_bowl(sample: Sample, stroke: float) -> bool:
    """Many hands write في with a ya that is a bare bowl. After another letter it looks like nothing
    is there. A full ya has its head above the bowl, so some columns cross two strokes."""
    solid = (sample.ink > INK).astype(np.int8)
    _, top, _, height, _ = largest_stroke(sample)
    body = np.pad(solid[top:top + height], ((1, 0), (0, 0)))
    crossed = (np.diff(body, axis=0) == 1).sum(0)
    return int((crossed >= 2).sum()) < stroke


def largest_stroke(sample: Sample) -> np.ndarray:
    _, _, stats, _ = cv2.connectedComponentsWithStats((sample.ink > INK).astype(np.uint8))
    return stats[1 + stats[1:, 4].argmax()]


def settle(samples: list[Sample], font_reach: float, stroke: float) -> None:
    """Keep lone letters from floating: how far they reach below the line should agree between samples."""
    reach = []
    for sample in samples:
        mark = sample.letters[0].mark
        if mark and mark[0] == "below":
            _, top, _, height, _ = largest_stroke(sample)
            bottom = top + height
        else:  # the largest stroke can be a hamza, when the letter itself is in two parts
            bottom = bounds(sample.ink > INK)[1]
        reach.append(bottom - sample.base)
    # The base font votes twice, so that a single wrong sample cannot define the letter.
    usual = float(np.median([*reach, font_reach, font_reach]))
    for sample, own in zip(samples, reach):
        sample.base += own - float(np.clip(own, usual - stroke, usual + stroke))


def best_of(samples: list[Sample]) -> list[Sample]:
    return sorted(samples, key=lambda s: s.cost)[:MAX_SAMPLES]


def fill_in(hand: Hand, families: dict, marks: dict[str, list[Mark]]) -> None:
    """Give letter forms with few samples of their own a borrowed body with other dots, and the base font."""
    for letter in every_form(hand.language):
        some = hand.samples.setdefault((letter,), [])
        if len(some) < 2:
            key = (Letter(letter.family, letter.joined_right, letter.joined_left),)
            for body in best_of(families.get(key, [])):
                sample = with_mark(body, letter, marks[letter.mark[1]] if letter.mark else [], hand.stroke)
                if sample:
                    sample.cost += BORROWED_COST
                    some.append(sample)
    if hand.language == "ur":
        urdu.add_built(hand, families, marks)
    for letter in every_form(hand.language):
        hand.samples[(letter,)].append(hand.font_sample(letter))


# ---------- checking with the reader ----------
def practise(hand: Hand, reader: Reader, progress: Progress) -> None:
    """Write practice lines, read them back, and charge the samples that the reader cannot read.

    Practice words are random letters: in real words the reader guesses from the context, and would
    accept a kaf that looks like a lam.
    """
    rng = random.Random(1)
    lines = urdu.PRACTICE_LINES if hand.language == "ur" else PRACTICE_LINES
    for number in range(lines):
        progress(number / lines)
        untested = [key for key, some in hand.samples.items() if any(not s.tests for s in some)]
        aimed = rng.sample(untested, min(len(untested), PRACTICE_WORDS * 3 // 4))
        words = [word_around(key, rng) for key in aimed]
        words += [random_word(rng, hand.language) for _ in range(PRACTICE_WORDS - len(words))]
        drawings = [draw_word(hand, word, number, practising=True) for word in words]
        for drawing, certainty in zip(drawings, read_back(hand, reader, words, drawings)):
            for sample, sure in zip(drawing.samples, certainty):
                sample.tests.append(max(-6.0, sure))
    for some in hand.samples.values():
        for sample in some:
            sample.cost += -float(np.mean(sample.tests)) if sample.tests else UNTESTED_COST
        # A sample that costs much more than the best one is never chosen.
        limit = min(sample.cost for sample in some) + 6.0
        some[:] = [sample for sample in some if sample.cost <= limit]


def read_back(hand: Hand, reader: Reader, words: list[str], drawings: list[Drawing]) -> list[list[float]]:
    """Read a line of drawn words. For every word: the least certain letter of each of its samples."""
    found = reader.find(as_line(*write_line(hand, drawings), hand.line_height), " ".join(words))
    results, start = [], 0
    for word, drawing in zip(words, drawings):
        results.append(worst_per_sample(drawing.samples, found[start:]))
        start += len(word) + 1
    return results


def write_line(hand: Hand, drawings: list[Drawing]) -> tuple[np.ndarray, float]:
    """Put words next to each other with this writer's usual space."""
    rng, placed = random.Random(1), []
    for drawing in drawings:
        x = left_of(placed[-1], drawing.ink, drawing.base, gap(hand, "word", rng), hand.stroke) if placed else 0
        placed.append(Placed(drawing.ink, x, drawing.base))
    return paste(placed)


def worst_per_sample(samples: list[Sample], found: list[Found]) -> list[float]:
    """The least certain letter of each sample. `found` starts at the first letter of the first sample."""
    result, position = [], 0
    for sample in samples:
        length = sum(len(letter.text) for letter in sample.letters)
        result.append(min(f.certainty for f in found[position:position + length]))
        position += length
    return result


def word_around(letters: tuple[Letter, ...], rng: random.Random) -> str:
    """A practice word that contains these letters in the same joining forms."""
    text = "".join(letter.text for letter in letters)
    if letters[0].joined_right:
        text = rng.choice("بسعفمل") + text
    if letters[-1].joined_left:
        text += rng.choice("بسعفمن")
    return text


def random_word(rng: random.Random, language: str = "ar") -> str:
    letters, endings = PRACTICE_LETTERS, ["", "", "", "ة", "ى", "لا"]
    if language == "ur":
        letters, endings = urdu.PRACTICE_LETTERS, urdu.PRACTICE_ENDINGS
    word = "".join(rng.choice(letters) for _ in range(rng.randint(3, 5)))
    return word + rng.choice(endings)


def repair_words(hand: Hand, reader: Reader, words: list[str], progress: Progress) -> dict[str, bool]:
    """Read words back and note for each what must be avoided, until every letter is there.

    Returns for each word whether all its letters were found in the end. The checks need the reader and
    take too long for live drawing, so they are done once, for common words.
    """
    words = list(dict.fromkeys(words))
    open_repairs = {word: Repair() for word in words}
    best = {}  # word: (certainty of its worst letter, repair)
    for attempt in range(1, REPAIR_TRIES + 1):
        waiting = list(open_repairs)
        lines = [waiting[i:i + WORDS_PER_LINE] for i in range(0, len(waiting), WORDS_PER_LINE)]
        for number, line in enumerate(lines):
            progress((attempt - 1 + number / len(lines)) / REPAIR_TRIES)
            drawings = [draw_word(hand, word, 0, open_repairs[word]) for word in line]
            for word, drawing, certainty in zip(line, drawings, read_back(hand, reader, line, drawings)):
                repair = open_repairs[word]
                if word not in best or min(certainty) > best[word][0]:
                    best[word] = (min(certainty), Repair(list(repair.samples), list(repair.letters)))
                if min(certainty) > LOST:
                    del open_repairs[word]
                    continue
                for sample, sure in zip(drawing.samples, certainty):
                    if sure <= LOST:
                        repair.samples.append(sample)
                        if attempt == REPAIR_TRIES - 1:
                            repair.letters += sample.letters  # the last try takes the base font
        if not open_repairs:
            break
    hand.repairs.update((word, repair) for word, (_, repair) in best.items() if repair.samples)
    return {word: certainty > LOST for word, (certainty, _) in best.items()}


def as_line(ink: np.ndarray, base: float, line_height: float) -> np.ndarray:
    """Put words on an empty line of usual height and enough width.

    The reader was trained on whole lines and stretches short pictures, which would distort them.
    """
    up = max(0, int(0.6 * line_height - base))
    down = max(0, int(line_height - up - ink.shape[0]))
    ink = np.pad(ink, ((up, down), (6, 6)))
    return np.pad(ink, ((0, 0), (max(0, int(2.8 * ink.shape[0]) - ink.shape[1]), 0)))
