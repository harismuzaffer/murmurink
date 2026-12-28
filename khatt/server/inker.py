"""Draws words in a handwriting, one at a time on its own thread, and remembers recent ones."""
import asyncio
import logging
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

from khatt.handwriting import Profile, WordInk
from khatt.handwriting.letters import ARABIC_LETTERS
from khatt.server.handwritings import Handwritings
from khatt.server.problems import Problem

log = logging.getLogger(__name__)

MAX_WORD = 60
REMEMBERED_WORDS = 4_000
# Farsi kaf and ya: a handwriting draws its Arabic ones, and only at the end of a word does the ya look different.
FARSI_KAF, FARSI_YA = "ک", "ی"


def is_writable(word: str) -> bool:
    """Whether a handwriting has all letters of this word. It is learned from Arabic, so English and most
    Urdu words are not: their letters would be missing, wrong or not joined."""
    # The same form that is drawn. It also takes ligature characters apart.
    text = unicodedata.normalize("NFKC", word)
    letters = [c for c in text if unicodedata.category(c).startswith("L") and c != "ـ"]
    if letters and letters[-1] == FARSI_YA:
        return False
    return all(c in ARABIC_LETTERS or c in (FARSI_KAF, FARSI_YA) for c in letters)


class Inker:
    """Draws words for saved handwritings and for the one being previewed."""

    def __init__(self, handwritings: Handwritings):
        self.handwritings = handwritings
        self.profiles: dict[str, Profile] = {}
        self.revisions: dict[str, str] = {}  # part of the ink's address, so that no cache mixes two versions
        self.drawn: OrderedDict[tuple, WordInk] = OrderedDict()
        # One thread: profiles need not be thread-safe, and drawing never competes with itself.
        self.thread = ThreadPoolExecutor(1, thread_name_prefix="ink")

    def add_profile(self, handwriting: str, profile: Profile) -> None:
        """Make a freshly learned profile drawable before it is saved."""
        self.revisions[handwriting] = ""
        self.profiles[handwriting] = profile

    def replace(self, handwriting: str, profile: Profile, revision: str) -> None:
        """Draw a saved handwriting with its new version from now on."""
        self.forget(handwriting)
        self.revisions[handwriting] = revision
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
        if not 1 <= len(word) <= MAX_WORD or any(c.isspace() for c in word) or not is_writable(word):
            raise Problem("bad_word")
        key = (handwriting, word, seed)
        if key not in self.drawn:
            profile = await self.open(handwriting)
            try:
                ink = await asyncio.get_running_loop().run_in_executor(self.thread, profile.draw_word, word, seed)
            except ValueError as error:  # nothing in it can be drawn, for example an emoji
                raise Problem("bad_word") from error
            if handwriting not in self.profiles:
                raise Problem("not_found", 404)  # deleted while this word was being drawn
            if self.profiles[handwriting] is not profile:
                return await self.draw(handwriting, word, seed)  # replaced meanwhile: this ink is the old one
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

    def close(self) -> None:
        """Stop the drawing thread."""
        self.thread.shutdown(wait=False, cancel_futures=True)
