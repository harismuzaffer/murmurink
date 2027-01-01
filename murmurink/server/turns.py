"""Whose turn it is. Listening and learning each need most of the processor, so few can do it at once.

To let more people in, raise the numbers here. Everything else is written for any number.
"""
import time
from dataclasses import dataclass, field

from murmurink.accounts import Session
from murmurink.server.dictation import Dictation
from murmurink.server.places import Places
from murmurink.server.problems import Problem

MAX_SPEAKERS = 1
MAX_LEARNERS = 1
MAX_UPLOADS = 2  # each may hold up to 125 MB of pictures in memory


@dataclass
class Recording:
    """Who is dictating, and when the last new word came."""

    account: str
    session: Session | None = None
    words: int = 0
    heard_at: float = field(default_factory=time.monotonic)

    def quiet_seconds(self, dictation: Dictation) -> float:
        """How long no new word has come. Must be asked now and then."""
        if len(dictation.sent) != self.words:
            self.words, self.heard_at = len(dictation.sent), time.monotonic()
        return time.monotonic() - self.heard_at


class Turns:
    """Who is dictating, learning and uploading now."""

    def __init__(self, places: Places):
        self.places = places
        self.dictations: dict[Dictation, Recording] = {}
        self.uploads = 0

    def speakers(self) -> list[str]:
        """The accounts that are dictating. A dictation that only waits for late ink does not count."""
        return [recording.account for dictation, recording in self.dictations.items() if not dictation.final_sent]

    def check_dictation(self, account: str) -> None:
        """Whether this account may start to speak."""
        speakers, learners = self.speakers(), self.places.learners()
        if account in speakers:
            raise Problem("busy", 409)
        if len(speakers) >= MAX_SPEAKERS:
            raise Problem("busy_other", 409)
        if learners:
            raise Problem("learning_now" if account in learners else "learning_other", 409)

    def check_learning(self, account: str) -> None:
        """Whether this account may start to learn. Its own running job would be replaced, never somebody else's."""
        speakers, learners = self.speakers(), self.places.learners()
        if speakers:
            raise Problem("listening_now" if account in speakers else "listening_other", 409)
        if len([one for one in learners if one != account]) >= MAX_LEARNERS:
            raise Problem("learning_other", 409)
