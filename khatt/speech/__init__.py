"""Live speech recognition: the types every speech engine follows."""
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

SAMPLE_RATE = 16_000


@dataclass(frozen=True)
class Transcript:
    """Everything recognised since the session was opened."""

    settled: list[str] = field(default_factory=list)  # will not change
    newest: list[str] = field(default_factory=list)  # may still change
    times: list[tuple[float, float]] = field(default_factory=list)  # start and end of the settled words, in seconds


class Session(Protocol):
    """One recording. Calls come one at a time, but not always from the same thread."""

    def feed(self, pcm: np.ndarray) -> Transcript | None:
        """Take float32 samples (16 kHz, -1 to 1, any length). Return None if no word changed."""

    def finish(self) -> Transcript:
        """End the recording. Every word in the result is settled."""


class SpeechEngine(Protocol):
    """Holds the loaded models. Built once, when the app starts."""

    def languages(self) -> list[str]:
        """Codes of the languages it can recognise, such as "ar"."""

    def open(self, language: str = "ar", expected: Sequence[str] = ()) -> Session:
        """Start a new recording. `expected` are names and phrases that are likely, spelled as they should be written."""
