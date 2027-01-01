"""From a page picture to its written lines, and the name and place of every letter on them."""
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np

from murmurink.handwriting import PageProblem
from murmurink.handwriting.english.reader import EnglishReader
from murmurink.handwriting.english.words import Word, name_words, share_in_words
from murmurink.handwriting.learning import Splitter, clean_page, edit_distance, turned
from murmurink.handwriting.page import PALE, InkPage, crop, guess_line_counts, line_centres, split_lines
from murmurink.handwriting.reader import best_path, certainties

FEWEST_LETTERS = 30
# Doubt is how unsure the reader is of the letters it sees. Measured on 23 pages of as many writers: 0.03 to 0.15 the
# right way up, 0.31 for one who writes capitals only; 0.35 or more when turned; 0.54 or more on pages in Arabic.
CLEAR_PAGE = 0.22  # certainly the right way up
UNREADABLE = 0.42
FEW_WORDS = 0.2  # share of letters in known words; a page that lies on its side can give clear letters, but no words
HOPELESS = 0.50  # with another number of lines the page would not become clear either
GLANCE = 5  # lines that are read to see whether a turned page is worth reading
WRONG_TEXT = 0.65  # share of letters that the reader reads differently from the given text
LETTER = 10  # area of the smallest strokes that are surely writing, in squares of the pen width
NEARBY = 15  # a dot is at most this far from other writing, in pen widths
FAINT = 0.6  # a small mark that is nowhere darker than this is not from the pen
MOST_LEAN, LEAN_STEP = 1.0, 0.05  # columns to the right for each row upwards


@dataclass
class Place:
    """Where a letter is. `certainty` is a log-probability: 0 is sure."""

    letter: str
    centre: float
    certainty: float


@dataclass
class WrittenWord:
    text: str
    sure: bool  # whether these are certainly its letters
    places: list[Place]


@dataclass
class WrittenLine:
    """One line, with the slant of the hand taken out of its picture."""

    ink: np.ndarray
    words: list[WrittenWord]
    stroke: float  # pen width


@dataclass
class WrittenPage:
    lines: list[WrittenLine]
    stroke: float
    darkness: float
    line_height: float
    slant: float


@dataclass
class Layout:
    """One way to split a page into lines, with what the reader sees in them."""

    lines: list[np.ndarray]
    scores: list[np.ndarray]
    pitch: float  # distance between lines
    doubt: float  # how unsure the reader is, 0 for certain
    letters: int


def lean(ink: np.ndarray, slant: float) -> np.ndarray:
    """Shear a picture to the right, or with a negative slant to the left. Rows stay where they are."""
    height, width = ink.shape
    room = int(np.ceil(abs(slant) * height)) + 1
    start = slant * height if slant > 0 else 0
    return cv2.warpAffine(ink, np.float32([[1, -slant, start], [0, 1, 0]]), (width + room, height), flags=cv2.INTER_LINEAR)


def find_slant(ink: np.ndarray) -> float:
    """The slant that, taken out, makes the upright strokes stand in as few columns as possible."""
    small = cv2.resize(ink, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    solid = (small > 0.5).astype(np.float32)

    def uprightness(slant: float) -> float:
        columns = (lean(solid, -slant) > 0.5).sum(0).astype(float)
        return float((columns ** 2).sum())  # squared, because the long strokes of tall letters say most
    return float(max(np.arange(-0.5, MOST_LEAN + 0.01, LEAN_STEP), key=uprightness))


def read_written_page(grey: np.ndarray, text: str, reader: EnglishReader,
                      still_wanted: Callable[[], None] = lambda: None) -> WrittenPage:
    """Find lines and letters. With an empty text the reader's own reading is used, corrected with a word list.

    `still_wanted` is called often and may raise to cancel. Raises PageProblem for a page that cannot be used.
    """
    page = clean_page(grey)
    page.ink = drop_dirt(page.ink, page.stroke)
    still_wanted()
    layout = find_layout(page, reader, still_wanted, text)
    slant = float(np.median([find_slant(line) for line in layout.lines]))
    pictures = [crop(lean(line, -slant)) for line in layout.lines]
    read = []
    for picture in pictures:
        still_wanted()
        read.append(reader.scores(picture))
    scores = [logp for logp, _ in read]
    named = given_words(scores, text, reader) if text else [name_words(reader, logp) for logp in scores]
    lines = []
    for picture, (logp, step), words in zip(pictures, read, named):
        found = [WrittenWord(word.text, word.sure, locate(reader, logp, step, word)) for word in words]
        lines.append(WrittenLine(picture, [word for word in found if word.places], page.stroke))
    sure = [word.sure for line in lines for word in line.words]
    if not any(sure) or np.mean(sure) < FEW_WORDS:
        raise PageProblem("text_mismatch" if text else "unreadable_page")
    return WrittenPage(lines, page.stroke, page.darkness, layout.pitch, slant)


def drop_dirt(ink: np.ndarray, stroke: float) -> np.ndarray:
    """Remove faint scraps and lone specks. A speck far below the last line would make that line's picture too high."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats((ink > PALE).astype(np.uint8), connectivity=8)
    is_writing = stats[:, cv2.CC_STAT_AREA] > LETTER * stroke ** 2
    is_writing[0] = False  # the paper
    if not is_writing.any():
        return ink
    away = cv2.distanceTransform((~is_writing[labels]).astype(np.uint8), cv2.DIST_L2, 3)
    ys, xs = np.nonzero(labels)
    mark = labels[ys, xs]
    darkest, nearest = np.zeros(count), np.full(count, np.inf)
    np.maximum.at(darkest, mark, ink[ys, xs])
    np.minimum.at(nearest, mark, away[ys, xs])
    is_dirt = ~is_writing & ((darkest < FAINT) | (nearest > NEARBY * stroke))
    is_dirt[0] = False
    # With its soft rim, which is paler than the marks themselves.
    around = cv2.dilate(is_dirt[labels].astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    return np.where(around & ((labels == 0) | is_dirt[labels]), 0, ink)


def find_layout(page: InkPage, reader: EnglishReader, still_wanted: Callable[[], None], text: str = "") -> Layout:
    """Find the lines of the page, turning a sideways one. Refuses what is certainly not English."""
    splitter, best, lowest = Splitter(reader, still_wanted), None, np.inf
    for quarter_turns in (0, 1, 3, 2):
        found = best_count(turned(page.ink, quarter_turns), splitter, thorough=not quarter_turns)
        if not found:
            continue
        cost = cost_of(found) + 1 - share_in_words([reader.read(logp) for logp in found.scores])
        if cost < lowest:
            best, lowest, turns = found, cost, quarter_turns
        if best.doubt < CLEAR_PAGE and lowest - cost_of(best) < 1 - FEW_WORDS:
            break
    if best and turns:  # a turned page was split with the first guess only
        best = best_count(turned(page.ink, turns), splitter, thorough=True) or best
    if best is None or best.doubt > UNREADABLE:
        raise PageProblem("text_mismatch" if text else "unreadable_page")
    if text and misread(best, text, reader) > WRONG_TEXT:
        raise PageProblem("text_mismatch")
    return best


def misread(layout: Layout, text: str, reader: EnglishReader) -> float:
    """Share of the letters that differ from the text."""
    read, wanted = "".join("".join(map(reader.read, layout.scores)).split()), "".join(text.split())
    return edit_distance(read, wanted) / max(len(read), len(wanted), 1)


def best_count(ink: np.ndarray, splitter: Splitter, thorough: bool) -> Layout | None:
    """Try the likely numbers of lines and keep the one that reads most clearly."""
    guess, *others = guess_line_counts(ink)
    if not thorough:
        guess = max(2, guess)  # two lines are often taken for one, and the other way round does no harm
        if split(ink, guess, splitter, glance=True).doubt > HOPELESS:
            return None  # which makes a refusal quicker
    counts = [guess, guess + 1, max(1, guess - 1), *others[:2], 2 * guess] if thorough else [guess]
    best = None
    for number, count in enumerate(dict.fromkeys(counts)):
        if number > 2 and (best is None or best.doubt > HOPELESS):
            break
        layout = split(ink, count, splitter)
        # A later count must be clearly better: the first guess is right more often than the others.
        if layout.letters >= FEWEST_LETTERS and (best is None or cost_of(layout) < cost_of(best) - 0.005):
            best = layout
    return best


def split(ink: np.ndarray, count: int, splitter: Splitter, glance: bool = False) -> Layout:
    """Split a page into this many lines, or fewer if some are empty, and read them. A glance is for a few of them."""
    centres = line_centres(ink, count)
    lines = split_lines(ink, centres)
    if glance:
        middle = max(0, (len(lines) - GLANCE) // 2)
        lines = lines[middle:middle + GLANCE]
    scores = [splitter.read(line)[0] for line in lines]
    seen = np.concatenate([some.max(1)[some.argmax(1) != 0] for some in scores] or [np.zeros(0)])
    pitch = float(np.median(np.diff(centres))) if len(centres) > 1 else float(ink.shape[0])
    return Layout(lines, scores, pitch, -float(seen.mean()) if len(seen) else np.inf, len(seen))


def cost_of(layout: Layout) -> float:
    """How unlikely it is that this is the right way to split the page."""
    # With too many lines, dots and tails land on lines of their own, which have hardly a letter.
    empty = np.mean([(some.argmax(1) != 0).sum() < 3 for some in layout.scores])
    # Lines that were taken together give few letters, however clear those are.
    return layout.doubt + 6 / layout.letters + 0.5 * float(empty)


def given_words(scores: list[np.ndarray], text: str, reader: EnglishReader) -> list[list[Word]]:
    """Spread a known text over the lines, by one alignment over all of them."""
    flat = " ".join(text.split())
    if sum(map(len, scores)) < 2 * len(flat):
        raise PageProblem("text_mismatch")  # hardly more steps than letters
    spans, _ = best_path(np.concatenate(scores), reader.characters(flat))
    ends = np.cumsum([len(some) for some in scores])
    result, position = [[] for _ in scores], 0
    for word in flat.split(" "):
        own = spans[position:position + len(word)]
        middle = np.median([np.mean(span) for span in own])
        line = min(int(np.searchsorted(ends, middle, "right")), len(scores) - 1)
        start = ends[line] - len(scores[line])
        first, last = max(own[0][0] - 1 - start, 0), min(own[-1][1] + 1 - start, len(scores[line]) - 1)
        if last - first >= len(word):
            result[line].append(Word(word, int(first), int(last), True))
        position += len(word) + 1
    return result


def locate(reader: EnglishReader, logp: np.ndarray, step: float, word: Word) -> list[Place]:
    """Place of each letter of a word on its line."""
    ids, some = reader.characters(word.text), logp[word.first:word.last + 1]
    if len(some) < len(ids):
        return []
    spans, path = best_path(some, ids)
    sure = certainties(some, ids, spans, path)
    return [Place(letter, ((start + end) / 2 + word.first + 0.5) * step, certainty)
            for letter, (start, end), certainty in zip(word.text, spans, sure)]
