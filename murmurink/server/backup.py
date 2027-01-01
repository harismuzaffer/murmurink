"""A saved handwriting, or everything of a person, as one file: to keep, or to open in the app or on another website.

The form is that of web/engine/store/backup.js, which also reads it: a ZIP with meta.json, profile.json and ink.npz. A file
with everything has words.json, and such three files for each handwriting in a folder 1/, 2/ and so on.
"""
import io
import json
import zipfile
from pathlib import Path

from murmurink.server.handwritings import describe, read_details
from murmurink.server.problems import Problem

FORMAT = "khatt-handwriting"
EVERYTHING = "khatt-everything"
MOST = 100  # handwritings in one file, and
LARGEST = 200 * 1024 * 1024  # its size: the page opens no more
VERSION = 1
LEARNED = ("profile.json", "ink.npz")  # and never the photos that very old handwritings still have


def pack(folder: Path) -> bytes:
    """The handwriting in this folder as one file."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        add(archive, folder)
    return file.getvalue()


def pack_all(folders: list[Path], words: list[dict]) -> bytes:
    """All these handwritings and the own words as one file."""
    if len(folders) > MOST:
        raise Problem("too_much_to_save", 409)
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("meta.json", json.dumps({"format": EVERYTHING, "version": VERSION}))
        archive.writestr("words.json", json.dumps({"words": words}, ensure_ascii=False))
        for number, folder in enumerate(folders, start=1):
            add(archive, folder, f"{number}/")
    if sum(entry.file_size for entry in archive.infolist()) > LARGEST:
        raise Problem("too_much_to_save", 409)
    return file.getvalue()


def add(archive: zipfile.ZipFile, folder: Path, place: str = "") -> None:
    """Put a handwriting into a file."""
    about = describe(folder, read_details(folder))
    meta = {"format": FORMAT, "version": VERSION} | {name: about[name] for name in ("name", "created", "pages")}
    if about["language"] != "ar":  # one without a language is Arabic, as in profile.json
        meta["language"] = about["language"]
    archive.writestr(f"{place}meta.json", json.dumps(meta, ensure_ascii=False))
    for name in LEARNED:
        if (folder / name).is_file():  # the stand-in for tests has no ink
            archive.write(folder / name, place + name)
