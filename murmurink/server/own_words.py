"""The user's own words: names and terms that the recogniser misspells. Kept in words.json."""
import json
import logging
from pathlib import Path

from murmurink.server.handwritings import write_json
from murmurink.server.problems import Problem

log = logging.getLogger(__name__)

MAX_OWN_WORDS = 500
MAX_HEARD = 10  # misspellings of one word
MAX_LENGTH = 60


class OwnWords:
    """The list, as {"text": how to write it, "heard": [how the recogniser wrote it before]}."""

    def __init__(self, data: Path):
        self.file = data / "words.json"
        self.seen = None  # the state of the file that `known` was read from
        self.known: list[dict] = []

    @property
    def words(self) -> list[dict]:
        """The list as it is on the disk: `python -m murmurink.accounts adopt` may bring one while the server runs."""
        try:
            details = self.file.stat()
            state = (details.st_ino, details.st_mtime_ns, details.st_size)
        except OSError:
            state = None
        if state is None or state != self.seen:
            self.known, self.seen = self.read(), state
        return self.known

    def read(self) -> list[dict]:
        """The saved list. One that cannot be read counts as empty, so that dictation still works."""
        try:
            return clean(json.loads(self.file.read_text(encoding="utf-8")))
        except FileNotFoundError:
            return []
        except (OSError, ValueError, Problem):
            log.exception("The user's own words could not be read")
            return []

    def replace(self, content: dict) -> None:
        """Check and save a new list."""
        words = clean(content)
        try:
            write_json(self.file, {"words": words})
        except OSError as error:
            log.exception("The user's own words could not be saved")
            raise Problem("storage_failed", 500) from error


def clean(content) -> list[dict]:
    """The words in {"words": [...]}, tidied, or a problem if this is something else."""
    words = content.get("words") if isinstance(content, dict) else None
    if not isinstance(words, list) or not all(isinstance(word, dict) for word in words):
        raise Problem("bad_request")
    if len(words) > MAX_OWN_WORDS:
        raise Problem("bad_own_words")
    return [{"text": clean_text(word.get("text")), "heard": clean_heard(word.get("heard", []))} for word in words]


def clean_heard(heard) -> list[str]:
    if not isinstance(heard, list):
        raise Problem("bad_request")
    if len(heard) > MAX_HEARD:
        raise Problem("bad_own_words")
    return [clean_text(text) for text in heard]


def clean_text(text) -> str:
    """One word or name with single spaces."""
    if not isinstance(text, str):
        raise Problem("bad_request")
    text = " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())
    if not 1 <= len(text) <= MAX_LENGTH:
        raise Problem("bad_own_words")
    return text
