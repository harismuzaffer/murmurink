"""Saved handwritings on disk: data/handwritings/<id>/ holds the profile, its pages and meta.json."""
import json
import logging
import os
import re
import secrets
import shutil
import time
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
    """The folder of saved handwritings."""

    def __init__(self, data: Path, method: HandwritingMethod):
        self.folder = data / "handwritings"
        self.method = method
        self.folder.mkdir(parents=True, exist_ok=True)
        # Handwriting is personal, so keep it out of git whatever the project's own rules say.
        ignore = data / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n")
        self.remove_leftovers()

    def remove_leftovers(self) -> None:
        """Remove what a crash left while saving or deleting: these folders hold the user's photos."""
        for folder in self.folder.glob(".*"):
            # Only names this class makes itself, in case somebody keeps other files here.
            if re.fullmatch(r"\.[0-9a-f]{12}", folder.name) and folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)

    def path(self, handwriting: str) -> Path:
        """The folder of a saved handwriting. Only ids made by `new_id` are accepted."""
        if not re.fullmatch(r"[0-9a-f]{12}", handwriting):
            raise Problem("not_found", 404)
        folder = self.folder / handwriting
        if not (folder / "meta.json").is_file():
            raise Problem("not_found", 404)
        return folder

    def all(self) -> list[dict]:
        """Every saved handwriting, oldest first."""
        found = []
        for meta in self.folder.glob("*/meta.json"):
            if meta.parent.name.startswith("."):
                continue  # still being written
            try:
                details = json.loads(meta.read_text(encoding="utf-8"))
                found.append({"id": meta.parent.name, "name": details["name"], "created": details["created"]})
            except (OSError, ValueError, KeyError, TypeError):
                log.exception("Skipping the damaged handwriting in %s", meta.parent)
        return sorted(found, key=lambda one: one["created"])

    def load(self, handwriting: str) -> Profile:
        """Read a saved profile."""
        return self.method.load(self.path(handwriting))

    def add(self, handwriting: str, name: str, profile: Profile, pages: list[np.ndarray], texts: list[str]) -> dict:
        """Save a learned profile, with its pages so that it can be learned again by a better method."""
        details = {"name": clean_name(name), "created": time.time(), "texts": texts}
        unfinished = self.folder / f".{handwriting}"
        try:
            unfinished.mkdir()
            profile.save(unfinished)
            for number, page in enumerate(pages, start=1):
                Image.fromarray(page).save(unfinished / f"page_{number}.png", compress_level=1)
            write_json(unfinished / "meta.json", details)
            # Renaming last means a half-written handwriting never shows up in the list.
            for file in unfinished.iterdir():
                flush(file)
            unfinished.rename(self.folder / handwriting)
            flush(self.folder)
        except Exception as error:
            shutil.rmtree(unfinished, ignore_errors=True)
            log.exception("Could not save a handwriting")
            raise Problem("storage_failed", 500) from error
        return {"id": handwriting, "name": details["name"], "created": details["created"]}

    def rename(self, handwriting: str, name: str) -> dict:
        """Change the name of a saved handwriting."""
        name = clean_name(name)
        meta = self.path(handwriting) / "meta.json"
        try:
            details = json.loads(meta.read_text(encoding="utf-8")) | {"name": name}
            write_json(meta, details)
        except (OSError, ValueError, TypeError) as error:
            log.exception("Could not rename the handwriting %s", handwriting)
            raise Problem("storage_failed", 500) from error
        return {"id": handwriting, "name": name, "created": details.get("created")}

    def delete(self, handwriting: str) -> None:
        """Remove a saved handwriting and its pages for good."""
        leaving = self.folder / f".{handwriting}"
        try:
            # Renamed first: if removing stops halfway, the rest is removed at the next start.
            self.path(handwriting).rename(leaving)
            shutil.rmtree(leaving)
        except OSError as error:
            log.exception("Could not remove the handwriting %s", handwriting)
            raise Problem("storage_failed", 500) from error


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
