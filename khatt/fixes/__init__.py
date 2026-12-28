"""Improving what was heard: names and phrases that the recogniser misspells, and slips of the tongue."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Heard:
    """One recognised word and when it was spoken, in seconds from the start of the recording."""

    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Fix:
    """Replace the words from index `start` up to `stop` by `text`; an empty text removes them."""

    start: int
    stop: int
    text: str
    is_sure: bool  # done at once, with a way back; otherwise only suggested to the user
    reason: str  # "phrase", "own_word" or "slip"
