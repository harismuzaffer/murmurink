"""Learning a handwriting in the background. Each person has one job at a time."""
import asyncio
import logging
import time

import numpy as np

from murmurink.handwriting import HandwritingMethod, PageProblem
from murmurink.server.handwritings import Handwritings, clean_name, new_id
from murmurink.server.inker import Inker
from murmurink.server.problems import LANGUAGE_NAMES, MESSAGES, Problem
from murmurink.server.uploads import decode_page

log = logging.getLogger(__name__)

FORGOTTEN_AFTER = 20  # seconds without a question from the page, which asks several times a second while it learns
PREVIEW_FORGOTTEN_AFTER = 30 * 60  # and every few minutes while it shows the preview


class Cancelled(Exception):
    """Raised inside the learning thread to stop it."""


class Job:
    """One attempt to learn a handwriting. Its id becomes the id of the saved handwriting.

    The photos and their texts are only here until learning ends, well or badly; they are never stored.
    """

    def __init__(self, files: list[bytes], texts: list[str], language: str = "ar"):
        self.id = new_id()
        self.language = language  # of the pages
        self.files = files
        self.texts = texts
        self.page_count = len(files)
        self.state = "learning"  # then "ready" or "failed"
        self.progress = 0.0
        self.problem: Problem | None = None
        self.profile = None
        self.cancelled = False
        self.last_asked = time.monotonic()

    def report(self, progress: float) -> None:
        """Called from the learning thread."""
        if time.monotonic() - self.last_asked > FORGOTTEN_AFTER:
            log.info("The page is gone; learning is stopped")
            self.cancelled = True
        if self.cancelled:
            raise Cancelled
        self.progress = min(1.0, max(0.0, float(progress)))

    def take_pages(self) -> list[np.ndarray]:
        """Decode the photos. Each file is dropped once it is decoded."""
        pages = []
        while self.files:
            self.report(0)  # notices a cancelled job between pages
            pages.append(decode_page(self.files.pop(0), len(pages) + 1))
        return pages

    def as_dict(self) -> dict:
        """The JSON form sent to the page."""
        return {"id": self.id, "state": self.state, "progress": self.progress,
                "error": self.problem.as_dict() if self.problem else None}


class Learning:
    """Holds the current job of one person. A new job replaces the old one.

    `workshop` is shared with everybody else: it lets only so many learn at the same moment.
    """

    def __init__(self, method: HandwritingMethod, handwritings: Handwritings, inker: Inker,
                 workshop: asyncio.Semaphore):
        self.method = method
        self.handwritings = handwritings
        self.inker = inker
        self.workshop = workshop
        self.job: Job | None = None
        self.task: asyncio.Task | None = None

    def start(self, files: list[bytes], texts: list[str], language: str = "ar") -> Job:
        """Start learning in the background."""
        self.discard()
        self.job = Job(files, texts, language)
        self.task = asyncio.create_task(self.run(self.job))
        return self.job

    def find(self, job_id: str) -> Job:
        """The current job, if it has this id."""
        if self.job is None or self.job.id != job_id:
            raise Problem("preview_gone", 404)
        self.job.last_asked = time.monotonic()
        return self.job

    @property
    def is_running(self) -> bool:
        """Whether a job is using the processor. A cancelled one stops by itself within seconds."""
        return self.job is not None and self.job.state == "learning" and not self.job.cancelled

    @property
    def is_over(self) -> bool:
        """Whether there is neither a job nor a preview, nor the rest of a cancelled job."""
        return self.job is None and (self.task is None or self.task.done())

    def discard(self) -> None:
        """Cancel the current job and drop what it learned."""
        if self.job:
            self.job.cancelled = True
            self.inker.forget(self.job.id)
            self.job = None

    def drop_if_forgotten(self) -> None:
        """Drop a job that is over, but that nobody has saved or left."""
        is_over = self.job is not None and self.job.state in ("ready", "failed")
        if is_over and time.monotonic() - self.job.last_asked > PREVIEW_FORGOTTEN_AFTER:
            log.info("A preview was forgotten and is dropped")
            self.discard()

    async def run(self, job: Job) -> None:
        """Learn, and record how it went."""
        async with self.workshop:
            try:
                profile = await asyncio.to_thread(self.learn, job)
            except Cancelled:
                job.problem = Problem("learning_stopped")  # shown if the page comes back after all
            except Problem as problem:
                job.problem = problem.without_origin()
            except PageProblem as problem:
                if problem.code not in MESSAGES:
                    log.error("The handwriting method reported an unknown problem: %s", problem.code)
                code = problem.code if problem.code in MESSAGES else "learning_failed"
                job.problem = Problem(code, page=problem.page, language=LANGUAGE_NAMES.get(job.language, ""))
            except FileNotFoundError:
                log.exception("The handwriting reader is missing")
                job.problem = Problem("reader_missing", 500)
            except Exception:
                log.exception("Learning a handwriting failed")
                job.problem = Problem("learning_failed", 500)
        job.files, job.texts = [], []
        if job.problem:
            job.state = "failed"
        elif not job.cancelled:
            job.profile = profile
            self.inker.add_profile(job.id, profile)
            job.state = "ready"

    def learn(self, job: Job):
        """Runs in a thread, because decoding and learning are slow."""
        return self.method.learn(job.take_pages(), job.texts, job.report, job.language)

    async def save(self, job_id: str, name: str) -> dict:
        """Save the learned handwriting under a name, once."""
        job = self.find(job_id)
        clean_name(name)
        if job.state != "ready":
            raise Problem("not_ready", 409)
        job.state = "saving"  # a second click must not save twice
        try:
            # On the drawing thread, because a profile must not be drawn with and saved at the same time.
            saved = await asyncio.get_running_loop().run_in_executor(
                self.inker.thread, self.handwritings.add, job.id, name, job.profile, job.page_count)
        except BaseException:
            job.state = "ready"
            raise
        if self.job is job:
            self.job = None  # saved, so a later job must not make the inker forget it
        return saved
