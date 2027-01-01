"""Saved handwritings on disk: handwritings/<id>/ holds what was learned and meta.json.

The photos and their texts are not stored. Handwritings from before that still hold them (`page_N.png`, and
`texts` in meta.json); they work the same, and nothing here removes them.
"""
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from murmurink.handwriting import HandwritingMethod, Profile
from murmurink.server.problems import Problem

log = logging.getLogger(__name__)

MAX_NAME = 40


def new_id() -> str:
    """A random id that is safe to use as a folder name."""
    return secrets.token_hex(6)


def clean_name(name) -> str:
    """Return a tidy name, or say that it cannot be used."""
    if not isinstance(name, str):
        raise Problem("bad_name")
    name = " ".join("".join(c for c in name if c.isprintable() or c.isspace()).split())
    if not 1 <= len(name) <= MAX_NAME:
        raise Problem("bad_name")
    return name


class Handwritings:
    """The folder of saved handwritings.

    A hidden folder `.<id>` beside them is unfinished or on its way out. Older versions could also replace a
    handwriting: `.<id>.new` is a complete new version that did not move in before a crash.
    """

    def __init__(self, data: Path, method: HandwritingMethod, limit: int | None = None):
        self.folder = data / "handwritings"
        self.method = method
        self.limit = limit  # how many there may be; None for as many as fit on the disk
        # Saving runs on another thread than listing, renaming and deleting.
        self.lock = threading.RLock()
        self.folder.mkdir(parents=True, exist_ok=True)
        # Handwriting is personal, so keep it out of git whatever the project's own rules say.
        ignore = data / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n")
        self.finish_replacements()
        self.remove_leftovers()

    def finish_replacements(self) -> None:
        """Let new versions move in that a crash held up. Must run before the leftovers are removed."""
        for new in self.folder.glob(".*.new"):
            if re.fullmatch(r"\.[0-9a-f]{12}\.new", new.name) and new.is_dir():
                log.warning("Finishing the replacement of the handwriting %s", new.name[1:13])
                try:
                    self.move_in(new.name[1:13])
                except OSError:
                    log.exception("It failed; both versions are kept until the next start")

    def remove_leftovers(self) -> None:
        """Remove what a crash left while saving or deleting: these folders hold the user's writing."""
        for folder in self.folder.glob(".*"):
            # Only names this class makes itself, in case somebody keeps other files here.
            is_ours = re.fullmatch(r"\.[0-9a-f]{12}", folder.name) and folder.is_dir()
            # Beside a new version that could not move in, this may be the only old one.
            if is_ours and not folder.with_name(f"{folder.name}.new").exists():
                shutil.rmtree(folder, ignore_errors=True)

    def path(self, handwriting: str) -> Path:
        """The folder of a saved handwriting. Only ids made by `new_id` are accepted."""
        if not re.fullmatch(r"[0-9a-f]{12}", handwriting):
            raise Problem("not_found", 404)
        folder = self.folder / handwriting
        with self.lock:
            if not (folder / "meta.json").is_file():
                raise Problem("not_found", 404)
        return folder

    def all(self) -> list[dict]:
        """Every saved handwriting, oldest first."""
        found = []
        with self.lock:
            for meta in self.folder.glob("*/meta.json"):
                if meta.parent.name.startswith("."):
                    continue  # still being written
                try:
                    found.append(describe(meta.parent, read_details(meta.parent)))
                except (OSError, ValueError, KeyError, TypeError):
                    log.exception("Skipping the damaged handwriting in %s", meta.parent)
        return sorted(found, key=lambda one: one["created"])

    def load(self, handwriting: str) -> Profile:
        """Read a saved profile."""
        return self.method.load(self.path(handwriting))

    def revision(self, handwriting: str) -> str:
        """Which version of the handwriting is saved. Empty, unless an older Murmurink has replaced it."""
        return read_details(self.path(handwriting)).get("revision", "")

    def check_room(self) -> None:
        """Say so if there may be no more handwritings."""
        if self.limit is not None and len(self.all()) >= self.limit:
            raise Problem("too_many_handwritings", 409, limit=self.limit)

    def add(self, handwriting: str, name: str, profile: Profile, pages: int) -> dict:
        """Save a profile that was learned from this many pages."""
        details = {"name": clean_name(name), "created": time.time(), "pages": pages, "language": profile.language}
        self.check_room()
        unfinished = self.folder / f".{handwriting}"
        try:
            write_folder(unfinished, details, profile)
            # Renaming last means a half-written handwriting never shows up in the list.
            unfinished.rename(self.folder / handwriting)
            flush(self.folder)
        except Exception as error:
            shutil.rmtree(unfinished, ignore_errors=True)
            log.exception("Could not save a handwriting")
            raise Problem("storage_failed", 500) from error
        return describe(self.folder / handwriting, details)

    def move_in(self, handwriting: str) -> None:
        """Put the complete new version in the place of the old one, then remove the old one."""
        current = self.folder / handwriting
        leaving = self.folder / f".{handwriting}"
        if current.exists():
            shutil.rmtree(leaving, ignore_errors=True)
            current.rename(leaving)
        try:
            (self.folder / f".{handwriting}.new").rename(current)
        except OSError:
            leaving.rename(current)
            raise
        flush(self.folder)
        shutil.rmtree(leaving, ignore_errors=True)  # if this fails, the next start does it

    def rename(self, handwriting: str, name: str) -> dict:
        """Change the name of a saved handwriting."""
        name = clean_name(name)
        with self.lock:
            folder = self.path(handwriting)
            try:
                details = read_details(folder) | {"name": name}
                write_json(folder / "meta.json", details)
                return describe(folder, details)
            except (OSError, ValueError, KeyError, TypeError) as error:
                log.exception("Could not rename the handwriting %s", handwriting)
                raise Problem("storage_failed", 500) from error

    def delete(self, handwriting: str) -> None:
        """Remove a saved handwriting for good, with the photos that an older one still has."""
        leaving = self.folder / f".{handwriting}"
        with self.lock:
            folder = self.path(handwriting)
            try:
                for hidden in (leaving, self.folder / f".{handwriting}.new"):  # left over from an earlier failure
                    if hidden.exists():
                        shutil.rmtree(hidden)
                # Renamed first: if removing stops halfway, the rest is removed at the next start.
                folder.rename(leaving)
                shutil.rmtree(leaving)
            except OSError as error:
                log.exception("Could not remove the handwriting %s", handwriting)
                raise Problem("storage_failed", 500) from error


def read_details(folder: Path) -> dict:
    """What meta.json says about a handwriting."""
    return json.loads((folder / "meta.json").read_text(encoding="utf-8"))


def describe(folder: Path, details: dict) -> dict:
    """What the page needs to know about a handwriting."""
    count = details.get("pages", len(details.get("texts", [])))  # older ones hold the texts of their pages
    return {"id": folder.name, "name": details["name"], "created": details["created"], "pages": count,
            "language": details.get("language", "ar")}  # all were Arabic before they said it


def write_folder(folder: Path, details: dict, profile: Profile) -> None:
    """Write a complete handwriting folder and wait until it is on the disk."""
    if folder.exists():
        shutil.rmtree(folder)  # left over from an earlier failure
    folder.mkdir()
    profile.save(folder)
    write_json(folder / "meta.json", details)
    for file in folder.iterdir():
        flush(file)
    flush(folder)


def write_json(path: Path, content: dict) -> None:
    """Replace a JSON file in one step, so that a crash cannot leave half of it."""
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")
    flush(temporary)
    os.replace(temporary, path)


def flush(path: Path) -> None:
    """Wait until a file or folder is on the disk; otherwise a power cut could leave it empty."""
    handle = os.open(path, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)
