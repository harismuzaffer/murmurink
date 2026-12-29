"""A saved handwriting as one file, for its owner to keep or to open in the app.

The form is that of web/engine/store/backup.js, which also reads it: a ZIP with meta.json, profile.json and ink.npz.
"""
import io
import json
import zipfile
from pathlib import Path

from khatt.server.handwritings import describe, read_details

FORMAT = "khatt-handwriting"
VERSION = 1
LEARNED = ("profile.json", "ink.npz")  # and never the photos that very old handwritings still have


def pack(folder: Path) -> bytes:
    """The handwriting in this folder as one file."""
    about = describe(folder, read_details(folder))
    meta = {"format": FORMAT, "version": VERSION} | {name: about[name] for name in ("name", "created", "pages")}
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("meta.json", json.dumps(meta, ensure_ascii=False))
        for name in LEARNED:
            if (folder / name).is_file():  # the stand-in for tests has no ink
                archive.write(folder / name, name)
    return file.getvalue()
