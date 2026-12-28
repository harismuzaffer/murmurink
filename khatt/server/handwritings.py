"""Saved handwritings on disk: data/handwritings/<id>/ holds the profile, its pages and meta.json."""
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image

from khatt.handwriting import HandwritingMethod, Profile
from khatt.server.problems import Problem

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

    Hidden folders beside them are steps on the way, so that a crash never costs a saved handwriting:
    `.<id>` is unfinished or on its way out, and `.<id>.new` is a complete new version about to move in.
    """

    def __init__(self, data: Path, method: HandwritingMethod):
        self.folder = data / "handwritings"
        self.method = method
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
        """Remove what a crash left while saving or deleting: these folders hold the user's photos."""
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
        """Which version of the handwriting is saved; empty until it is replaced for the first time."""
        return read_details(self.path(handwriting)).get("revision", "")

    def count_pages(self, handwriting: str) -> int:
        """How many pages it was learned from. A problem if their photos are not here."""
        folder = self.path(handwriting)
        try:
            count = len(read_details(folder)["texts"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            log.exception("Could not read about the handwriting %s", handwriting)
            raise Problem("photos_missing", 409) from error
        if not has_photos(folder, count):
            raise Problem("photos_missing", 409)
        return count

    def read_pages(self, handwriting: str, report: Callable[[float], None]) -> tuple[list[np.ndarray], list[str]]:
        """The pages it was learned from and their texts. Calls `report(0)` before each page."""
        count = self.count_pages(handwriting)
        folder = self.path(handwriting)
        pages = []
        try:
            for number in range(1, count + 1):
                report(0)
                with Image.open(page_file(folder, number)) as picture:
                    pages.append(np.asarray(picture.convert("L")))
            return pages, read_details(folder)["texts"]
        except (OSError, SyntaxError) as error:  # SyntaxError: how Pillow reports some damaged files
            self.path(handwriting)  # says so if it was deleted in the meantime
            log.exception("Could not read the pages of the handwriting %s", handwriting)
            raise Problem("photos_missing", 409) from error

    def add(self, handwriting: str, name: str, profile: Profile, pages: list[np.ndarray], texts: list[str]) -> dict:
        """Save a learned profile, with its pages so that it can be learned again."""
        details = {"name": clean_name(name), "created": time.time(), "texts": texts}
        unfinished = self.folder / f".{handwriting}"
        try:
            write_folder(unfinished, details, profile, pages)
            # Renaming last means a half-written handwriting never shows up in the list.
            unfinished.rename(self.folder / handwriting)
            flush(self.folder)
        except Exception as error:
            shutil.rmtree(unfinished, ignore_errors=True)
            log.exception("Could not save a handwriting")
            raise Problem("storage_failed", 500) from error
        return describe(self.folder / handwriting, details)

    def replace(self, handwriting: str, revision: str, profile: Profile, pages: list[np.ndarray],
                texts: list[str]) -> dict:
        """Save a new version under the same id and name. The old one stays until the new one is complete."""
        self.path(handwriting)  # says so if it was deleted
        unfinished = self.folder / f".{handwriting}"
        try:
            write_folder(unfinished, {}, profile, pages)
            with self.lock:
                # Read now, because it may have been renamed or deleted while this was being written.
                details = read_details(self.path(handwriting)) | {"texts": texts, "revision": revision}
                write_json(unfinished / "meta.json", details)
                unfinished.rename(self.folder / f".{handwriting}.new")
                flush(self.folder)
                self.move_in(handwriting)
        except Exception as error:
            self.drop_new(handwriting)
            if isinstance(error, Problem):
                raise
            log.exception("Could not replace the handwriting %s", handwriting)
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

    def drop_new(self, handwriting: str) -> None:
        """Remove a new version that did not move in."""
        unfinished = self.folder / f".{handwriting}"
        new = self.folder / f".{handwriting}.new"
        try:
            if new.exists():
                if not (self.folder / handwriting).exists():
                    return  # the old version could not move back, so `unfinished` is it; the next start repairs this
                # Renamed first: half of it must not look complete to the next start.
                new.rename(unfinished)
        except OSError:
            log.exception("A new version of the handwriting %s is left behind", handwriting)
            return
        shutil.rmtree(unfinished, ignore_errors=True)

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
        """Remove a saved handwriting and its pages for good."""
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
    count = len(details.get("texts", []))
    return {"id": folder.name, "name": details["name"], "created": details["created"],
            "pages": count, "has_photos": has_photos(folder, count), "revision": details.get("revision", "")}


def page_file(folder: Path, number: int) -> Path:
    """Where a page is kept, counted from 1."""
    return folder / f"page_{number}.png"


def has_photos(folder: Path, count: int) -> bool:
    """Whether every page it was learned from is stored. A copied handwriting may have come without them."""
    return count > 0 and all(page_file(folder, number).is_file() for number in range(1, count + 1))


def write_folder(folder: Path, details: dict, profile: Profile, pages: list[np.ndarray]) -> None:
    """Write a complete handwriting folder and wait until it is on the disk."""
    if folder.exists():
        shutil.rmtree(folder)  # left over from an earlier failure
    folder.mkdir()
    profile.save(folder)
    for number, page in enumerate(pages, start=1):
        Image.fromarray(page).save(page_file(folder, number), compress_level=1)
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
