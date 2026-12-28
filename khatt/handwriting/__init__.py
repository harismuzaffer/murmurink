"""Handwriting: the types that every handwriting method follows.

A method is a module or object with `learn(pages, texts, progress) -> Profile` and `load(folder) -> Profile`.
"""
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class WordInk:
    """One drawn word. The right edge of the picture is where the word starts."""

    png: bytes  # transparent
    width: int
    height: int
    baseline: float  # pixels from the top
    advance: float  # width the word takes on the line, without the space after it


class Profile(Protocol):
    """One person's handwriting."""

    line_height: float  # distance between two written lines, in the same pixels as WordInk

    def draw_word(self, word: str, seed: int) -> WordInk:
        """Draw a word. The same word and seed always give the same ink."""

    def save(self, folder: Path) -> None:
        """Write the profile into an existing folder."""


class HandwritingMethod(Protocol):
    """What the server needs from a handwriting method."""

    def learn(self, pages: list[np.ndarray], texts: list[str], progress: Callable[[float], None]) -> Profile:
        """Learn from greyscale uint8 pages, already the right way up, and the text of each page.

        `progress` takes 0 to 1. It raises an exception to cancel, which must be let through.
        """

    def load(self, folder: Path) -> Profile:
        """Read a profile written by `Profile.save`."""


class PageProblem(Exception):
    """A page cannot be learned from. `code` is one of the codes in khatt/server/problems.py."""

    def __init__(self, code: str, page: int | None = None):
        super().__init__(code)
        self.code = code
        self.page = page  # counted from 1
