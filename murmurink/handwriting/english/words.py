"""Name the written words. The reader's own spelling is corrected with a word list, and doubtful words are left out.

A page has far more letters than a handwriting needs, so a word that is not certain costs little when it is skipped,
but a wrongly named letter would be drawn in many words later.
"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from murmurink.handwriting.english.reader import PUNCTUATION, EnglishReader
from murmurink.handwriting.reader import best_path

WORDS = Path(__file__).with_name("words.txt")  # made by tools/make_english_words.py
MOST_CHANGES = 2  # letters by which the reading may differ from a word of the list
MOST_OPTIONS = 25  # words that are compared with the picture itself
LARGEST_LOSS = 1.6  # how much less likely per letter the word may be than what the reader saw
CLEAR_WINNER = 1.0  # the next word of the list must be this much less likely
UNLISTED = 0.10  # doubt per letter up to which a word that is in no list, such as a name, is believed


@dataclass
class Word:
    """A word of a line and the rows of the reader's scores that hold it."""

    text: str
    first: int
    last: int
    sure: bool


class WordList:
    """English words, and which of them a reading could mean."""

    def __init__(self):
        self.words = np.array(WORDS.read_text("utf-8").split())
        self.known = {word.lower() for word in self.words.tolist()}
        self.lengths = np.array([len(word) for word in self.words])
        self.counts = np.stack([count_letters(word) for word in self.words])

    def near(self, read: str) -> list[str]:
        """The words of the list that differ least from a reading."""
        # Two changed letters differ in at most four letter counts, which is quick to compare.
        fitting = np.abs(self.lengths - len(read)) <= MOST_CHANGES
        fitting[fitting] = np.abs(self.counts[fitting] - count_letters(read)).sum(1) <= 2 * MOST_CHANGES
        near = [(changed_letters(word.lower(), read.lower()), word) for word in self.words[fitting].tolist()]
        return [word for changes, word in sorted(near) if changes <= MOST_CHANGES][:MOST_OPTIONS]


@lru_cache(maxsize=1)
def word_list() -> WordList:
    return WordList()


def count_letters(word: str) -> np.ndarray:
    counts = np.zeros(26, np.int8)
    for letter in word.lower():
        if "a" <= letter <= "z":
            counts[ord(letter) - ord("a")] += 1
    return counts


def changed_letters(first: str, second: str) -> int:
    """Fewest letters to add, drop or change. Plain loops, because words are too short for numpy to pay."""
    row = list(range(len(second) + 1))
    for count, letter in enumerate(first, start=1):
        before, row[0] = row[0], count
        for k, other in enumerate(second, start=1):
            before, row[k] = row[k], min(row[k] + 1, row[k - 1] + 1, before + (letter != other))
    return row[-1]


def share_in_words(texts: list[str]) -> float:
    """Share of the letters that stand in words of the list. Words of one or two letters come about by chance."""
    words = [word.strip(PUNCTUATION).lower() for text in texts for word in text.split()]
    known = sum(len(word) for word in words if len(word) > 2 and word in word_list().known)
    return known / max(1, sum(map(len, words)))


def name_words(reader: EnglishReader, logp: np.ndarray) -> list[Word]:
    """Every word of a line as well as it can be told."""
    words = [name_word(reader, logp[first:last + 1], first, last) for first, last in split_words(logp, reader.ids[" "])]
    return [word for word in words if word]


def name_word(reader: EnglishReader, logp: np.ndarray, first: int, last: int) -> Word | None:
    read = reader.read(logp).strip()
    if not read:
        return None
    core = read.strip(PUNCTUATION)
    if core and not any(c.isdigit() for c in core):
        before, _, after = read.partition(core)
        likely = {}
        for word in word_list().near(core):
            for spelling in {word, word.capitalize()} if core[0].isupper() else {word}:
                text = before + spelling + after
                likely[text] = likelihood(logp, reader.characters(text))
        ranked = sorted(likely, key=likely.get, reverse=True)
        if ranked and (logp.max(1).sum() - likely[ranked[0]]) / len(ranked[0]) < LARGEST_LOSS:
            second = likely[ranked[1]] if len(ranked) > 1 else -np.inf
            return Word(ranked[0], first, last, likely[ranked[0]] - second > CLEAR_WINNER)
    letters = logp[logp.argmax(1) != 0]
    return Word(read, first, last, -letters.max(1).mean() < UNLISTED)


def split_words(logp: np.ndarray, space: int) -> list[tuple[int, int]]:
    """First and last row of each word, cut in the middle of the spaces that the reader saw."""
    best = logp.argmax(1)
    cuts, start = [0], None
    for row, letter in enumerate([*best, -1]):
        if letter == space and start is None:
            start = row
        elif letter != space and start is not None:
            cuts.append((start + row) // 2)
            start = None
    cuts.append(len(best))
    return [(a, b - 1) for a, b in zip(cuts, cuts[1:]) if ((best[a:b] > 0) & (best[a:b] != space)).any()]


def likelihood(logp: np.ndarray, ids: list[int]) -> float:
    """Log-probability of the most likely way to read `ids` in these rows."""
    if len(logp) < len(ids):
        return -np.inf
    return float(best_path(logp, ids)[1].sum())
