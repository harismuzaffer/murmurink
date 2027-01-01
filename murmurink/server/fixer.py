"""Looks for known phrases, own words and slips, on a thread of its own, so that no recognised word waits for it."""
import asyncio
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from types import ModuleType

from murmurink.fixes import Fix, Heard
from murmurink.fixes.expected import expected
from murmurink.server.harakat import step_back

log = logging.getLogger(__name__)

PATIENCE = 2  # seconds; the harakat wait for the fixes


class Fixer:
    """The finders of `murmurink.fixes`. Each is None in an app without it."""

    def __init__(self, phrases: ModuleType | None, slips: ModuleType | None):
        self.phrases, self.slips = phrases, slips
        self.thread = ThreadPoolExecutor(1, thread_name_prefix="fixes", initializer=step_back)
        self.last: Future | None = None

    async def find(self, words: list[Heard], language: str, own_words: list[dict]) -> list[Fix]:
        """What could be better in these words. A finder that fails finds nothing."""
        if self.last and not self.last.done():
            return []  # still busy with a search that took too long
        self.last = self.thread.submit(self.work, words, language, own_words)
        try:
            return await asyncio.wait_for(asyncio.wrap_future(self.last), PATIENCE)
        except TimeoutError:
            log.error("The search for fixes did not end in time")
            return []

    def work(self, words: list[Heard], language: str, own_words: list[dict]) -> list[Fix]:
        """Runs on the thread. What the user asked to write in a certain way goes before slips."""
        found = []
        for name, search in (("phrases", self.find_phrases), ("slips", self.find_slips)):
            try:
                found += [fix for fix in search(words, language, own_words) if 0 <= fix.start < fix.stop <= len(words)]
            except Exception:
                log.exception("Looking for %s failed", name)
        return found

    def find_phrases(self, words, language, own_words):
        if self.phrases is None:
            return []
        own = [self.phrases.OwnWord(word["text"], word["heard"]) for word in own_words]
        return self.phrases.find(words, language, own)

    def find_slips(self, words, language, _):
        return [] if self.slips is None else self.slips.find(words, language)

    def expected(self, language: str, own_words: list[dict]) -> list[str]:
        """What to tell the recogniser before a recording. Without it a dictation works too, only less well."""
        if self.phrases is None:
            return []
        try:
            return expected(language, [word["text"] for word in own_words])
        except Exception:
            log.exception("The expected phrases could not be listed")
            return []

    def forget(self) -> None:
        """Forget all words that were asked about, because somebody deletes everything. The finders keep recent ones."""
        self.thread.submit(clear_caches, [self.phrases, self.slips])

    def close(self) -> None:
        """Stop the thread."""
        self.thread.shutdown(wait=False, cancel_futures=True)


def clear_caches(modules: list[ModuleType | None]) -> None:
    """Empty every `lru_cache` of these modules."""
    for module in filter(None, modules):
        for function in vars(module).values():
            if hasattr(function, "cache_clear"):
                function.cache_clear()
