"""Learning a handwriting in the background, one at a time."""
import asyncio
import logging
import time

from khatt.handwriting import HandwritingMethod, PageProblem
from khatt.server.handwritings import Handwritings, clean_name, new_id
from khatt.server.inker import Inker
from khatt.server.problems import MESSAGES, Problem
from khatt.server.uploads import decode_page

log = logging.getLogger(__name__)


FORGOTTEN_AFTER = 20  # seconds without a question from the page, which asks several times a second


class Cancelled(Exception):
    """Raised inside the learning thread to stop it."""


class Job:
    """One attempt to learn a handwriting. Its id becomes the id of the saved handwriting.

    If it `improves` a saved handwriting, that one keeps its id, and this id marks the new version.
    """

    def __init__(self, texts: list[str], improves: str | None = None):
        self.id = new_id()
        self.improves = improves
        self.saved_pages = 0  # how many of the pages were there before
        self.texts = texts
        self.pages = []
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

    def as_dict(self) -> dict:
        """The JSON form sent to the page."""
        return {"id": self.id, "state": self.state, "progress": self.progress,
                "error": self.problem.as_dict() if self.problem else None}


class Learning:
    """Holds the one current job. A new job replaces the old one."""

    def __init__(self, method: HandwritingMethod, handwritings: Handwritings, inker: Inker):
        self.method = method
        self.handwritings = handwritings
        self.inker = inker
        self.job: Job | None = None
        self.task: asyncio.Task | None = None

    def start(self, files: list[bytes], texts: list[str], improves: str | None = None) -> Job:
        """Start learning in the background, together with the pages of the handwriting it `improves`."""
        self.discard()
        self.job = Job(texts, improves)
        previous = self.task
        self.task = asyncio.create_task(self.run(self.job, files, previous))
        return self.job

    def find(self, job_id: str) -> Job:
        """The current job, if it has this id."""
        if self.job is None or self.job.id != job_id:
            raise Problem("not_found", 404)
        self.job.last_asked = time.monotonic()
        return self.job

    @property
    def is_running(self) -> bool:
        """Whether a job is using the processor. A cancelled one stops by itself within seconds."""
        return self.job is not None and self.job.state == "learning" and not self.job.cancelled

    def discard(self) -> None:
        """Cancel the current job and drop what it learned."""
        if self.job:
            self.job.cancelled = True
            self.inker.forget(self.job.id)
            self.job = None

    async def run(self, job: Job, files: list[bytes], previous: asyncio.Task | None) -> None:
        """Decode the pages, learn from them, and record how it went."""
        if previous:
            await asyncio.wait([previous])  # it is cancelled already; never learn twice at once
        try:
            profile = await asyncio.to_thread(self.learn, job, files)
        except Cancelled:
            job.problem = Problem("learning_stopped")  # shown if the page comes back after all
        except Problem as problem:
            job.problem = problem
        except PageProblem as problem:
            if problem.code not in MESSAGES:
                log.error("The handwriting method reported an unknown problem: %s", problem.code)
            code = problem.code if problem.code in MESSAGES else "learning_failed"
            is_saved = problem.page is not None and problem.page <= job.saved_pages
            job.problem = Problem(code, page=problem.page, **({"saved": True} if is_saved else {}))
        except FileNotFoundError:
            log.exception("The handwriting reader is missing")
            job.problem = Problem("reader_missing", 500)
        except Exception:
            log.exception("Learning a handwriting failed")
            job.problem = Problem("learning_failed", 500)
        if job.problem:
            job.state = "failed"
        elif not job.cancelled:
            job.profile = profile
            self.inker.add_profile(job.id, profile)
            job.state = "ready"

    def learn(self, job: Job, files: list[bytes]):
        """Runs in a thread, because decoding and learning are slow."""
        if job.improves:
            job.pages, texts = self.handwritings.read_pages(job.improves, job.report)
            job.saved_pages = len(job.pages)
            job.texts = texts + job.texts
        for number, data in enumerate(files, start=job.saved_pages + 1):
            job.report(0)  # notices a cancelled job between pages
            job.pages.append(decode_page(data, number))
        return self.method.learn(job.pages, job.texts, job.report)

    async def save(self, job_id: str, name: str) -> dict:
        """Save the learned handwriting under a name."""
        job = self.find(job_id)
        clean_name(name)
        if job.improves:
            raise Problem("bad_request")
        return await self.store(job, self.handwritings.add, job.id, name, job.profile, job.pages, job.texts)

    async def replace(self, job_id: str) -> dict:
        """Put the learned version in the place of the handwriting it improves."""
        job = self.find(job_id)
        if not job.improves:
            raise Problem("bad_request")
        saved = await self.store(job, self.handwritings.replace,
                                 job.improves, job.id, job.profile, job.pages, job.texts)
        self.inker.forget(job.id)  # the preview
        self.inker.replace(job.improves, job.profile, job.id)
        return saved

    async def store(self, job: Job, action, *given) -> dict:
        """Write a finished job to the disk, once."""
        if job.state != "ready":
            raise Problem("not_ready", 409)
        job.state = "saving"  # a second click must not save twice
        try:
            # On the drawing thread, because a profile must not be drawn with and saved at the same time.
            saved = await asyncio.get_running_loop().run_in_executor(self.inker.thread, action, *given)
        except BaseException:
            job.state = "ready"
            raise
        if self.job is job:
            self.job = None  # saved, so a later job must not make the inker forget it
        return saved
