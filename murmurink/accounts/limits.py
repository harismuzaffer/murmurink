"""Limits against guessing, kept in memory: a restart of the server forgets them, which nobody outside can cause.

Each key (an address, a name) has a number of free tries. A used one comes back after a while. Nobody is ever
locked out for good, and a browser that has logged in to an account before has tries of its own (see `web.py`),
so that a stranger who keeps guessing at a name cannot keep its owner out.
"""
import math
import time
from collections.abc import Callable, Hashable

from murmurink.accounts.problems import AccountProblem

MAX_KEYS = 10_000  # per limit; keeps the memory small when somebody invents names and addresses


class Limit:
    """At most `tries` at once for each key, and one more every `seconds`."""

    def __init__(self, tries: int, seconds: float, clock: Callable[[], float] = time.monotonic):
        self.tries = tries
        self.seconds = seconds
        self.clock = clock
        self.free_at: dict[Hashable, float] = {}  # when all tries of a key will be back

    def wait(self, key: Hashable) -> int:
        """Seconds until this key may try again; 0 if it may now."""
        full = self.free_at.get(key, 0) - self.clock()
        return max(0, math.ceil(full - (self.tries - 1) * self.seconds))

    def take(self, key: Hashable) -> None:
        """Use one try."""
        if key not in self.free_at and len(self.free_at) >= MAX_KEYS:
            self.make_room()
        self.free_at[key] = max(self.free_at.get(key, 0), self.clock()) + self.seconds

    def give_back(self, key: Hashable) -> None:
        """The try was no guess: it succeeded."""
        if key in self.free_at:
            self.free_at[key] -= self.seconds

    def make_room(self) -> None:
        """Forget what is over, and at least a tenth: those that used the fewest tries."""
        now = self.clock()
        kept = sorted(((end, key) for key, end in self.free_at.items() if end > now), key=lambda pair: pair[0], reverse=True)
        self.free_at = {key: end for end, key in kept[:MAX_KEYS * 9 // 10]}


def take_all(*pairs: tuple[Limit, Hashable]) -> None:
    """Use one try of every limit, or none of any and say how long to wait.

    The tries are taken before the password is checked, so that many requests at once get no extra ones.
    """
    wait = max(limit.wait(key) for limit, key in pairs)
    if wait:
        raise AccountProblem("too_many_tries", 429, seconds=wait)
    for limit, key in pairs:
        limit.take(key)
