"""Draws words in a handwriting, one at a time on its own thread, and remembers recent ones."""
import asyncio
import logging
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from murmurink.handwriting import Profile, WordInk
from murmurink.handwriting.letters import ARABIC_LETTERS, URDU_LETTERS, clean
from murmurink.server.handwritings import Handwritings
from murmurink.server.problems import Problem

log = logging.getLogger(__name__)

MAX_WORD = 60
REMEMBERED_WORDS = 4_000
# Farsi kaf and ya: a handwriting draws its Arabic ones, and only at the end of a word does the ya look different.
FARSI_KAF, FARSI_YA = "ک", "ی"


def is_writable(word: str, language: str = "ar") -> bool:
    """Whether a handwriting for this language has all letters of a word. One for Arabic cannot write English and most
    Urdu words: their letters would be missing, wrong or not joined. One for Urdu can write most Arabic words."""
    # The same form that is drawn. It also takes ligature characters apart.
    text = unicodedata.normalize("NFKC", word)
    letters = [c for c in text if unicodedata.category(c).startswith("L") and c != "ـ"]
    if language == "en":
        return all("LATIN" in unicodedata.name(c, "") for c in letters)
    if language == "ur":
        return all(c in URDU_LETTERS for c in clean("".join(letters), "ur"))
    if letters and letters[-1] == FARSI_YA:
        return False
    return all(c in ARABIC_LETTERS or c in (FARSI_KAF, FARSI_YA) for c in letters)


class Inker:
    """Draws words for the saved handwritings of one person and for the one being previewed.

    `thread` is shared by all: one thread, because profiles need not be thread-safe, and drawing never competes
    with itself.
    """

    def __init__(self, handwritings: Handwritings, thread: ThreadPoolExecutor):
        self.handwritings = handwritings
        self.profiles: dict[str, Profile] = {}
        self.revisions: dict[str, str] = {}  # part of the ink's address, so that no cache mixes two versions
        self.drawn: OrderedDict[tuple, WordInk] = OrderedDict()
        self.thread = thread

    def add_profile(self, handwriting: str, profile: Profile) -> None:
        """Make a freshly learned profile drawable before it is saved."""
        self.revisions[handwriting] = ""
        self.profiles[handwriting] = profile

    def forget(self, handwriting: str) -> None:
        """Drop a deleted handwriting."""
        self.profiles.pop(handwriting, None)
        self.revisions.pop(handwriting, None)
        for key in [key for key in self.drawn if key[0] == handwriting]:
            del self.drawn[key]

    async def open(self, handwriting: str) -> Profile:
        """The profile, read from disk the first time. That takes over a second, so call it early."""
        if handwriting not in self.profiles:
            return await asyncio.get_running_loop().run_in_executor(self.thread, self.read, handwriting)
        return self.profiles[handwriting]

    def read(self, handwriting: str) -> Profile:
        """Runs on the drawing thread. Two callers may both wait for the same profile."""
        if handwriting in self.profiles:
            return self.profiles[handwriting]
        try:
            # Stored here, on the drawing thread, so that the next caller in the queue finds it.
            self.revisions[handwriting] = self.handwritings.revision(handwriting)
            self.profiles[handwriting] = self.handwritings.load(handwriting)
            return self.profiles[handwriting]
        except Problem:
            raise
        except Exception as error:
            log.exception("Could not read the handwriting %s", handwriting)
            raise Problem("unreadable_handwriting", 500) from error

    async def draw(self, handwriting: str, word: str, seed: int) -> WordInk:
        """Draw a word, or return it from memory."""
        if not 1 <= len(word) <= MAX_WORD or any(c.isspace() for c in word):
            raise Problem("bad_word")
        key = (handwriting, word, seed)
        if key not in self.drawn:
            profile = await self.open(handwriting)
            if not is_writable(word, profile.language):
                raise Problem("bad_word")
            try:
                ink = await asyncio.get_running_loop().run_in_executor(self.thread, profile.draw_word, word, seed)
            except ValueError as error:  # nothing in it can be drawn, for example an emoji
                raise Problem("bad_word") from error
            if handwriting not in self.profiles:
                raise Problem("not_found", 404)  # deleted while this word was being drawn
            self.drawn[key] = ink
        self.drawn.move_to_end(key)
        ink = self.drawn[key]
        while len(self.drawn) > REMEMBERED_WORDS:
            self.drawn.popitem(last=False)
        return ink

    async def reference(self, handwriting: str, word: str, seed: int) -> dict:
        """Draw a word and return what the page needs to place it. All sizes are in ink pixels."""
        ink = await self.draw(handwriting, word, seed)
        query = urlencode({"word": word, "seed": seed, "revision": self.revisions[handwriting]})
        return {
            "src": f"/api/handwritings/{handwriting}/ink.png?{query}",
            "width": ink.width, "height": ink.height, "baseline": ink.baseline, "advance": ink.advance,
            "line_height": self.profiles[handwriting].line_height,
        }
