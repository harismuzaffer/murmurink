"""Learn an English hand from written pages."""
import random
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path

import cv2
import numpy as np

from murmurink.handwriting import PageProblem
from murmurink.handwriting.drawing import Drawing, Placed, paste
from murmurink.handwriting.english.cutting import DOTTED, CutWord, cut_line
from murmurink.handwriting.english.drawing import draw_word, upright
from murmurink.handwriting.english.pages import WrittenLine, WrittenPage, read_written_page
from murmurink.handwriting.english.reader import EnglishReader
from murmurink.handwriting.english.samples import LONGEST, EnglishHand, take_sample
from murmurink.handwriting.english.words import likelihood
from murmurink.handwriting.memory import give_back, return_large_blocks
from murmurink.handwriting.reader import best_path, certainties
from murmurink.handwriting.samples import Repair, Sample, side_gap

# Letters that stand on the writing line, and those of them that are as high as an x.
SITTING = set("abcdehiklmnorstuvwxzABCDEFGHIKLMNOPRSTUVWXYZ0123456789")
SMALL = set("acemnorsuvwxz")
DEEP = set("gjpqy")
OUTGROWN = 0.6  # heights of an x by which a letter may be higher, deeper or wider than usual; more is not its own ink
OFF_THE_LINE = 0.3  # the same for a letter that should stand on the writing line, but hangs or floats
SHRUNK = 0.5  # of the usual width; a neighbour has a part of a letter that is narrower
DOTS_USUAL = 0.25  # share of the letters i and j with a dot from which one without it is a slip of the pen
NO_DOT = 1.5  # cost of such a slip
LOST = -2.5  # a letter read with less certainty than this is missing or wrong
MAX_SAMPLES = 6  # of the same letters
MAX_COST = 2.2  # above this a sample looks too different from the others of its letters
UNTESTED_COST = 0.8
BADLY_READ = 1.0  # a sample whose tests are this unsure on average is not used at all
SAMPLES_PER_LINE = 12
ROOM_ALONE = 1.5  # paper between samples that are read alone, in heights of an x
ALONE_COST, WORST_ALONE = 0.15, 12.0
MISREAD_ALONE = 3.0  # loss per letter; single letters are kept, because many are hard to tell without a word
PRACTICE_LINES, PRACTICE_WORDS = 40, 10
WORDS_PER_LINE, REPAIR_TRIES = 6, 4
COMMON_WORDS = Path(__file__).with_name("common_words.txt").read_text("ascii").split()

Progress = Callable[[float], None]


def learn_hand(pages: list[np.ndarray], texts: list[str], progress: Progress) -> EnglishHand:
    """Learn from greyscale pages. Raises PageProblem when a page cannot be used.

    A page with an empty text is read by the reader itself. Only words that it is sure of are used then.
    """
    return_large_blocks()
    reader = EnglishReader()
    progress(0.02)
    written = []
    for number, (page, text) in enumerate(zip(pages, texts, strict=True), start=1):
        done = 0.02 + 0.28 * (number - 1) / len(pages)
        try:
            written.append(read_written_page(page, text, reader, lambda done=done: progress(done)))
        except PageProblem as problem:
            raise PageProblem(problem.code, number) from problem
        reader.give_back_memory()  # cleaning the next page needs much memory, but not the reader
        give_back()
        progress(0.02 + 0.28 * number / len(pages))
    hand = make_hand(written, lambda done: progress(0.3 + 0.1 * done))
    written.clear()
    read_alone(hand, reader, lambda done: progress(0.4 + 0.15 * done))
    practise(hand, reader, lambda done: progress(0.55 + 0.2 * done))
    repair_words(hand, reader, COMMON_WORDS, lambda done: progress(0.75 + 0.25 * done))
    progress(1.0)
    return hand


# ---------- from lines to samples ----------
def make_hand(pages: list[WrittenPage], progress: Progress = lambda done: None) -> EnglishHand:
    """Collect samples of letters and of runs of letters, with a first guess of how good each one is."""
    found, gaps, heights, joints, sways = defaultdict(list), {"letter": [], "word": []}, [], [], []
    lines, cut = [line for page in pages for line in page.lines], []
    for number, line in enumerate(lines):
        progress(number / len(lines))
        words = cut_line(line)
        level, sway = writing_line(line, words)
        sways.append(sway)
        heights += x_heights(words)
        measure_gaps(words, line, gaps)
        for word in words:
            joints += [joint is not None for joint in word.joints]
            word.owner = word.owner.astype(np.uint8)  # small, because the words of all pages are kept until the end
            cut.append((line, word, level))
    stroke, darkness, line_height, slant = np.median(
        [(page.stroke, page.darkness, page.line_height, page.slant) for page in pages], 0).tolist()
    x_height = float(np.median(heights)) if heights else 6 * stroke
    foreign = find_outgrown([(word, level) for _, word, level in cut], x_height) | beside_nothing(word for _, word, _ in cut)
    dotted = [has_dot(word.owner == k + 1) for _, word, _ in cut
              for k, place in enumerate(word.places) if place.letter in DOTTED and place.certainty > LOST]
    charge = NO_DOT if dotted and np.mean(dotted) >= DOTS_USUAL else 0.0
    for line, word, level in cut:
        if word.sure:
            collect(line, word, level, foreign, charge, found)
    hand = EnglishHand(stroke, line_height, darkness, slant, x_height, gaps, joined=float(np.mean(joints or [0])),
                       sway=min(float(np.median(sways)), stroke / 2))
    for letters, some in found.items():
        kept = best_of(some, letters, hand)
        if kept:
            hand.samples[letters] = kept
    return hand


def writing_line(line: WrittenLine, words: list[CutWord]) -> tuple[np.ndarray, float]:
    """Row of the writing line in every column, from the letters that stand on it, and how much it sways."""
    places, bottoms = [], []
    for word in words:
        for k, place in enumerate(word.places):
            rows = np.flatnonzero((word.owner == k + 1).any(1))
            if place.letter in SITTING and place.certainty > LOST and len(rows):
                places.append(place.centre)
                bottoms.append(rows[-1] + 1)
    columns = np.arange(line.ink.shape[1])
    if len(places) < 4:
        return np.full(len(columns), np.median(bottoms) if bottoms else line.ink.shape[0] * 0.7), 0.0
    order = np.argsort(places)
    places, bottoms = np.array(places)[order], np.array(bottoms, float)[order]
    good = np.ones(len(places), bool)
    for _ in range(3):  # a letter that was cut wrongly must not pull the line
        slope, start = np.polyfit(places[good], bottoms[good], 1) if good.sum() > 8 else (0.0, np.median(bottoms[good]))
        off = np.abs(bottoms - (slope * places + start))
        good = off < max(2.0, 2 * np.median(off))
    rest = bottoms - (slope * places + start)
    local = [np.median(rest[max(0, i - 3):i + 4]) for i in range(len(rest))]  # writing lines sway a little
    return slope * columns + start + np.interp(columns, places, local), float(np.std(local))


def x_heights(words: list[CutWord]) -> list[int]:
    """Heights of the small letters."""
    found = []
    for word in words:
        for k, place in enumerate(word.places):
            rows = np.flatnonzero((word.owner == k + 1).any(1))
            if place.letter in SMALL and place.certainty > LOST and len(rows):
                found.append(int(rows[-1] + 1 - rows[0]))
    return found


def measure_gaps(words: list[CutWord], line: WrittenLine, gaps: dict[str, list[float]]) -> None:
    """Room between letters that are not connected, and between words. Measured in the mirror, as it is used."""
    def room(first: np.ndarray, second: np.ndarray) -> float | None:
        return side_gap(first[:, ::-1], second[:, ::-1], line.stroke)

    for word in words:
        for k, joint in enumerate(word.joints):
            value = room(word.owner == k + 1, word.owner == k + 2) if joint is None else None
            if value is not None:
                gaps["letter"].append(value)
    for a, b in zip(words, words[1:]):
        width = b.left + b.owner.shape[1]
        first, second = np.zeros((line.ink.shape[0], width), bool), np.zeros((line.ink.shape[0], width), bool)
        end = min(width, a.left + a.owner.shape[1])
        first[:, a.left:end] = a.owner[:, :end - a.left] > 0
        second[:, b.left:] = b.owner > 0
        value = room(first, second)
        if value is not None and value > 0:
            gaps["word"].append(value)


def find_outgrown(words: list[tuple[CutWord, np.ndarray]], x_height: float) -> set[tuple[int, int]]:
    """Letters with ink of a neighbour or of another line, as (id of the word, index): they are much larger than usual, or
    the neighbour is much narrower."""
    reaches, kinds = defaultdict(list), defaultdict(list)
    for word, level in words:
        for k, place in enumerate(word.places):
            own = word.owner == k + 1
            rows, columns = np.flatnonzero(own.any(1)), np.flatnonzero(own.any(0))
            if not place.letter.isalnum() or not len(rows):
                continue
            here = level[int(np.clip(place.centre, 0, len(level) - 1))]
            reach = (here - rows[0], rows[-1] + 1 - here, columns[-1] - columns[0])
            # A dot is there or not, so letters with one are compared with all tall letters.
            kind = "small" if place.letter in SMALL else "deep" if place.letter in DEEP else "tall"
            kinds[kind].append(reach)
            reaches[kind if place.letter in DOTTED else place.letter, kind].append((id(word), k, reach))
    outgrown = set()
    for (letter, kind), some in reaches.items():
        is_known = len(some) > 2 and letter != kind
        usual = np.median([reach for *_, reach in some] if is_known else kinds[kind], 0)
        for word, k, reach in some:
            up, down, wide = np.subtract(reach, usual) / x_height
            is_off = (letter in SITTING or kind == "small") and abs(down) > OFF_THE_LINE
            if max(up, down) > OUTGROWN or is_off or is_known and wide > OUTGROWN:
                outgrown.add((word, k))
            elif is_known and reach[2] < SHRUNK * usual[2]:
                outgrown.update({(word, k - 1), (word, k), (word, k + 1)})
    return outgrown


def beside_nothing(words: Iterable[CutWord]) -> set[tuple[int, int]]:
    """Letters beside one that got no ink, as in `find_outgrown`. A comma that touches the last letter went to it."""
    found = set()
    for word in words:
        inked = set(np.unique(word.owner))
        for k in range(len(word.places)):
            if k + 1 not in inked:
                found.update({(id(word), k - 1), (id(word), k + 1)})
    return found


def has_dot(letter: np.ndarray) -> bool:
    """Whether one part of a letter i or j stands above another."""
    count, _, stats, _ = cv2.connectedComponentsWithStats(letter.astype(np.uint8), connectivity=8)
    tops, highs = stats[1:, cv2.CC_STAT_TOP], stats[1:, cv2.CC_STAT_HEIGHT]
    lowest = int(np.argmax(tops + highs)) if count > 1 else 0
    return any(tops[k] + highs[k] <= tops[lowest] + 0.35 * highs[lowest] for k in range(count - 1) if k != lowest)


def collect(line: WrittenLine, word: CutWord, level: np.ndarray, foreign: set[tuple[int, int]], no_dot: float,
            found: dict[str, list[Sample]]) -> None:
    """Take a sample of every run of letters in the word, without those in `foreign`. `no_dot` is the cost of an i or j
    without its dot."""
    many = len(word.places)
    slips = [no_dot * (place.letter in DOTTED and not has_dot(word.owner == k + 1)) for k, place in enumerate(word.places)]
    for first in range(many):
        for last in range(first, min(many, first + LONGEST)):
            if (id(word), last) in foreign:
                break  # neither this run nor a longer one
            if (first and not word.clean[first - 1]) or (last < many - 1 and not word.clean[last]):
                continue  # the cut goes through a letter
            # One wrong letter spoils the whole run, so the worst letter counts.
            doubt = max(-place.certainty for place in word.places[first:last + 1])
            sample = take_sample(line, word, level, first, last) if doubt < -LOST else None
            if sample:
                sample.cost = 0.4 * doubt + sum(slips[first:last + 1])
                found[word.text[first:last + 1]].append(sample)


def best_of(some: list[Sample], letters: str, hand: EnglishHand) -> list[Sample]:
    """The most usual samples. One that looks different from the others was probably cut or named wrongly."""
    if len(letters) == 1 and letters in SMALL:
        some = [s for s in some if 0.45 * hand.x_height < s.ink.shape[0] - 5 < 1.9 * hand.x_height]
    if not some:
        return []
    shape = np.array([(*s.ink.shape, s.base) for s in some], float)
    usual = np.median(shape, 0)
    for sample, (high, wide, base), unlike in zip(some, shape, unlikeness(some, hand.x_height)):
        sample.cost += (abs(np.log(wide / usual[1])) + 1.5 * abs(np.log(high / usual[0]))
                        + abs(base - usual[2]) / hand.x_height + 2 * float(unlike))
    return sorted((s for s in some if s.cost < MAX_COST), key=lambda s: s.cost)[:MAX_SAMPLES]


def unlikeness(some: list[Sample], x_height: float) -> np.ndarray:
    """How different each sample looks from the others of the same letters: 0 is equal, 1 has nothing in common.

    A letter that lost a part to its neighbour, or brought a part of it along, stands out here.
    """
    if len(some) < 3:
        return np.full(len(some), 0.4)  # nothing to compare with, so no better than a middling one
    scale, pictures = 12 / x_height, []
    for sample in some:
        high, wide = sample.ink.shape
        columns = 24 + 14 * len(sample.letters)
        # The writing line and the middle of the letters are at the same place in all pictures.
        move = np.float32([[scale, 0, columns / 2 - scale * wide / 2], [0, scale, 32 - scale * sample.base]])
        small = cv2.GaussianBlur(cv2.warpAffine(sample.ink, move, (columns, 48), flags=cv2.INTER_AREA), (0, 0), 1.2)
        pictures.append(small.ravel() / max(1e-6, float(np.linalg.norm(small))))
    alike = np.stack(pictures) @ np.stack(pictures).T
    np.fill_diagonal(alike, 0)
    nearest = max(1, len(some) // 2)  # many hands have two shapes of a letter, so half of the others is enough
    return 1 - np.sort(alike, 1)[:, -nearest:].mean(1)


# ---------- checking with the reader ----------
def read_alone(hand: EnglishHand, reader: EnglishReader, progress: Progress = lambda done: None) -> None:
    """Read every sample without neighbours, and charge or drop those that look like something else.

    This finds letters that took a stroke of their neighbour along or lost one to it. In a word the reader is
    more forgiving, because it expects words.
    """
    samples, misread = [sample for some in hand.samples.values() for sample in some], set()
    lines = [samples[i:i + SAMPLES_PER_LINE] for i in range(0, len(samples), SAMPLES_PER_LINE)]
    for number, line in enumerate(lines):
        progress(number / len(lines))
        room = round(ROOM_ALONE * hand.x_height)
        placed, x = [], 0
        for sample in line[::-1]:  # mirrored, so the line starts on the right
            placed.append(Placed(sample.ink, x, sample.base))
            x += sample.ink.shape[1] + room
        ink = np.pad(upright(paste(placed)[0]), ((0, 0), (room // 2, room - room // 2)))
        logp, step = reader.scores(ink)
        x = 0
        for sample in line:
            own = logp[round(x / step):round((x + sample.ink.shape[1] + room) / step)]
            x += sample.ink.shape[1] + room
            letters = reader.characters("".join(sample.letters))
            # How much more likely the reader finds what it sees than these letters.
            loss = max(0.0, float(own.max(1).sum()) - likelihood(own, letters))
            sample.cost += ALONE_COST * min(loss, WORST_ALONE)
            if len(letters) > 1 and loss > MISREAD_ALONE * len(letters):
                misread.add(id(sample))
    for letters, some in list(hand.samples.items()):
        some[:] = [sample for sample in some if id(sample) not in misread]
        if not some:
            del hand.samples[letters]


def practise(hand: EnglishHand, reader: EnglishReader, progress: Progress = lambda done: None) -> None:
    """Write words, read them back, charge the samples that are hard to read, and drop those that are misread."""
    rng = random.Random(1)
    for number in range(PRACTICE_LINES):
        progress(number / PRACTICE_LINES)
        # Letters seldom used in common words would otherwise stay untested.
        untested = [text for text, some in hand.samples.items() if len(text) == 1 and any(len(s.tests) < 2 for s in some)]
        aimed = rng.sample(untested, min(len(untested), PRACTICE_WORDS // 3))
        words = [word_with(letter, rng) for letter in aimed]
        words += rng.sample(COMMON_WORDS, PRACTICE_WORDS - len(words))
        drawings = [draw_word(hand, word, number, practising=True) for word in words]
        for drawing, certainty in zip(drawings, read_back(hand, reader, words, drawings)):
            for sample, sure in zip(drawing.samples, certainty):
                sample.tests.append(max(-6.0, sure))
    for letters, some in list(hand.samples.items()):
        for sample in some:
            sample.cost += 0.7 * -float(np.mean(sample.tests)) if sample.tests else UNTESTED_COST
        limit = min(sample.cost for sample in some) + 1.5  # one that costs much more is never chosen
        some[:] = [s for s in some if s.cost <= limit and (not s.tests or np.mean(s.tests) > -BADLY_READ)]
        if not some:
            del hand.samples[letters]


def word_with(letter: str, rng: random.Random) -> str:
    """A practice word with this letter in it."""
    if letter.islower():
        fitting = [word for word in COMMON_WORDS if letter in word]
        return rng.choice(fitting) if fitting else rng.choice("aeo") + letter + rng.choice("aeo")
    if letter.isupper():
        return letter + rng.choice(["and", "en", "ore", "is"])
    return letter + rng.choice("0123456789") if letter.isdigit() else rng.choice(COMMON_WORDS) + letter


def read_back(hand: EnglishHand, reader: EnglishReader, words: list[str], drawings: list[Drawing]) -> list[list[float]]:
    """Read a line of drawn words. For every word: the least certain letter of each of its samples."""
    placed, x = [], 0
    for drawing in drawings[::-1]:  # mirrored, so the line starts on the right
        placed.append(Placed(drawing.ink, x, drawing.base))
        x += drawing.ink.shape[1] + round(1.2 * hand.x_height)
    logp, _ = reader.scores(upright(paste(placed)[0]))
    ids = reader.characters(" ".join(words))
    if len(logp) < len(ids):
        return [[0.0] * len(drawing.samples) for drawing in drawings]  # too narrow to tell
    spans, path = best_path(logp, ids)
    sure, position, results = certainties(logp, ids, spans, path), 0, []
    for drawing in drawings:
        worst = []
        for sample in drawing.samples:
            worst.append(min(sure[position:position + len(sample.letters)]))
            position += len(sample.letters)
        results.append(worst)
        position += 1  # the space
    return results


def repair_words(hand: EnglishHand, reader: EnglishReader, words: list[str],
                 progress: Progress = lambda done: None) -> dict[str, bool]:
    """Read words back and note for each which samples must be avoided, until every letter is there.

    Returns for each word whether all its letters were found in the end. The checks take too long for live drawing, so
    they are done once, for common words.
    """
    open_repairs = {word: Repair() for word in dict.fromkeys(words)}
    best = {}  # word: (certainty of its worst letter, repair)
    for attempt in range(REPAIR_TRIES):
        waiting = list(open_repairs)
        lines = [waiting[i:i + WORDS_PER_LINE] for i in range(0, len(waiting), WORDS_PER_LINE)]
        for number, line in enumerate(lines):
            progress((attempt + number / len(lines)) / REPAIR_TRIES)
            drawings = [draw_word(hand, word, 0, open_repairs[word]) for word in line]
            for word, drawing, certainty in zip(line, drawings, read_back(hand, reader, line, drawings)):
                repair = open_repairs[word]
                if word not in best or min(certainty) > best[word][0]:
                    best[word] = (min(certainty), Repair(list(repair.samples)))
                if min(certainty) > LOST:
                    del open_repairs[word]
                    continue
                repair.samples += [sample for sample, sure in zip(drawing.samples, certainty) if sure <= LOST]
        if not open_repairs:
            break
    hand.repairs.update((word, repair) for word, (_, repair) in best.items() if repair.samples)
    return {word: certainty > LOST for word, (certainty, _) in best.items()}
