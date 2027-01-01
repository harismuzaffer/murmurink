"""Adds harakat to words on a thread of its own, so that no recognised word ever waits for them."""
import asyncio
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from types import ModuleType

log = logging.getLogger(__name__)

LOWER_PRIORITY = 10  # when the processor is busy, the speech engine goes first


class Harakat:
    """The model of `murmurink.harakat`, read when it is first needed. `module` is None in an app without it."""

    def __init__(self, module: ModuleType | None):
        self.module = module
        self.vowels = None
        self.thread = ThreadPoolExecutor(1, thread_name_prefix="harakat", initializer=step_back)

    def installed(self) -> bool:
        """Whether harakat can be offered at all."""
        return self.module is not None and self.module.installed()

    async def add(self, words: list[str]) -> list[str]:
        """The same words with harakat."""
        return await asyncio.get_running_loop().run_in_executor(self.thread, self.work, words)

    def work(self, words: list[str]) -> list[str]:
        """Runs on the harakat thread."""
        if self.vowels is None:
            self.vowels = self.module.load()
        marked = self.vowels.add(words)
        if len(marked) != len(words):
            raise RuntimeError(f"Harakat for {len(words)} words gave {len(marked)} words")
        return marked

    def close(self) -> None:
        """Stop the thread."""
        self.thread.shutdown(wait=False, cancel_futures=True)


def step_back() -> None:
    """Lower the priority of this thread only. Linux gives every thread its own."""
    if hasattr(os, "setpriority"):
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), LOWER_PRIORITY)
