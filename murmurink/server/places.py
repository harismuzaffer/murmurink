"""What the server has for each person. Without accounts there is one place, for whoever uses this computer.

A handler gets the place of the account that is logged in and works with nothing else, so what belongs to
somebody else does not exist for it.
"""
import asyncio
import logging
from collections import OrderedDict
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from murmurink.handwriting import HandwritingMethod
from murmurink.server.handwritings import Handwritings
from murmurink.server.inker import Inker
from murmurink.server.learning import Learning
from murmurink.server.own_words import OwnWords

log = logging.getLogger(__name__)

ONLY_ONE = ""  # the account of an app without accounts
MAX_READY = 6  # places of people who do nothing right now; reading one again takes a second
CLOSING_PATIENCE = 10  # seconds for what still works in a place that closes


class Place:
    """The handwritings, ink, own words and learning of one person."""

    def __init__(self, folder: Path, method: HandwritingMethod, drawing: ThreadPoolExecutor,
                 workshop: asyncio.Semaphore, limit: int | None):
        self.handwritings = Handwritings(folder, method, limit)
        self.own_words = OwnWords(folder)
        self.inker = Inker(self.handwritings, drawing)
        self.learning = Learning(method, self.handwritings, self.inker, workshop)
        self.users = 0  # requests and dictations that work here now

    @property
    def is_idle(self) -> bool:
        """Whether nothing would be lost if it was forgotten and read from the disk again."""
        return self.users == 0 and self.learning.is_over


class Places:
    """The places by account. `folder_of` says where the data of an account is; `limit` is how many
    handwritings each may have."""

    def __init__(self, folder_of: Callable[[str], Path], method: HandwritingMethod, learners: int,
                 limit: int | None = None):
        self.folder_of = folder_of
        self.method = method
        self.limit = limit
        self.drawing = ThreadPoolExecutor(1, thread_name_prefix="ink")
        self.workshop = asyncio.Semaphore(learners)  # a cancelled job goes on for a moment, so counting is not enough
        self.places: OrderedDict[str, Place] = OrderedDict()  # the last used one at the end

    @contextmanager
    def open(self, account: str) -> Iterator[Place]:
        """The place of an account, which stays the same one for as long as anybody uses it."""
        if account not in self.places:
            self.places[account] = Place(self.folder_of(account), self.method, self.drawing, self.workshop, self.limit)
        place = self.places[account]
        self.places.move_to_end(account)
        place.users += 1
        try:
            yield place
        finally:
            place.users -= 1
            self.forget_idle()

    def forget_idle(self) -> None:
        """Keep the memory small: every handwriting in use holds several megabytes."""
        idle = [account for account, place in self.places.items() if place.is_idle]
        for account in idle[:-MAX_READY]:
            del self.places[account]

    def learners(self) -> list[str]:
        """The accounts for which a handwriting is being learned now."""
        return [account for account, place in self.places.items() if place.learning.is_running]

    def drop_preview(self, account: str) -> None:
        """Forget what somebody has learned but not saved."""
        if account in self.places:
            self.places[account].learning.discard()

    def drop_forgotten_previews(self) -> None:
        """Forget previews that nobody has asked about for a long time: the page was closed."""
        for place in self.places.values():
            place.learning.drop_if_forgotten()
        self.forget_idle()

    async def close_place(self, account: str) -> None:
        """Stop everything in the place of an account that is being deleted, and wait until it writes no more."""
        place = self.places.pop(account, None)
        if place is None:
            return
        place.learning.discard()
        tasks = [place.learning.task] if place.learning.task else []
        # Whatever was saving does it on this thread.
        tasks.append(asyncio.get_running_loop().run_in_executor(self.drawing, lambda: None))
        _, late = await asyncio.wait(tasks, timeout=CLOSING_PATIENCE)
        if late:
            log.warning("Something of the closed account %s is still running; it can no longer save", account)

    def close(self) -> None:
        """Stop learning and drawing everywhere."""
        for place in self.places.values():
            place.learning.discard()
        self.drawing.shutdown(wait=False, cancel_futures=True)
