"""Moves what Murmurink kept before it had accounts into an account: handwritings and own words.

It copies, checks the copy, and only then lets it appear. The old files are only read, never changed or removed.
It may be repeated: what is in the account already stays as it is there. The server may run meanwhile, with
accounts, because it no longer uses the old files then.

Page photos and the texts of pages are left behind, since Murmurink does not keep them any more.
"""
import hashlib
import json
import os
import re
import shutil
from collections.abc import Callable
from pathlib import Path

from murmurink.accounts.store import flush, make_private_folder

HANDWRITING = re.compile(r"[0-9a-f]{12}")
LEFT_BEHIND = re.compile(r"page_\d+\.png|.*\.tmp")
DONE = "adopted.json"  # in the account: what was brought here, so that something deleted since does not come back
STAGE = ".adopting"


class CannotAdopt(Exception):
    """Something is not as it should be. Nothing of it was moved."""


def adopt(data: Path, account: Path, check: Callable[[Path], None], say: Callable[[str], None]) -> None:
    """Bring the old handwritings and own words of `data` into the folder of an account.

    `check` gets the folder of each copied handwriting and raises if it cannot be used. `say` reports to the user.
    """
    old = data / "handwritings"
    if list(old.glob(".*.new")):
        raise CannotAdopt(f"{old} has an unfinished replacement. Start Murmurink once without --accounts, then try again.")
    stage = account / STAGE
    shutil.rmtree(stage, ignore_errors=True)  # of an earlier try that was interrupted
    make_private_folder(stage)
    make_private_folder(account / "handwritings")
    done = read_json(account / DONE) if (account / DONE).exists() else []
    try:
        for folder in sorted(old.glob("*/meta.json")):
            name = folder.parent.name
            if HANDWRITING.fullmatch(name):
                adopt_handwriting(folder.parent, account, done, check, say)
        adopt_words(data / "words.json", account, done, say)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def adopt_handwriting(old: Path, account: Path, done: list[str], check: Callable, say: Callable) -> None:
    """Copy one handwriting to the stage, check it there, then rename it into place."""
    new = account / "handwritings" / old.name
    if old.name in done or new.exists():
        say(f"handwriting {old.name}: was brought here before, left as it is")
        remember(account, done, old.name)
        return
    copy = account / STAGE / old.name
    make_private_folder(copy)
    for file in sorted(old.iterdir()):
        if file.name != "meta.json" and not LEFT_BEHIND.fullmatch(file.name):
            copy_file(file, copy / file.name)
    details = read_json(old / "meta.json")
    details["pages"] = details.get("pages", len(details.pop("texts", [])))
    write_private(copy / "meta.json", json.dumps(details, ensure_ascii=False).encode())
    try:
        check(copy)
    except Exception as error:
        raise CannotAdopt(f"The copy of the handwriting {old.name} cannot be used ({error!r}). It was not moved.") from error
    flush(copy)
    copy.rename(new)
    flush(new.parent)
    remember(account, done, old.name)
    say(f"handwriting {old.name}: copied and checked")


def adopt_words(old: Path, account: Path, done: list[str], say: Callable) -> None:
    """Copy the list of own words, unless the account has one of its own."""
    if not old.exists():
        return
    if old.name in done or (account / old.name).exists():
        say("own words: the account has a list already, left as it is")
        return
    copy_file(old, account / STAGE / old.name)
    (account / STAGE / old.name).rename(account / old.name)
    flush(account)
    remember(account, done, old.name)
    say(f"own words: {len(read_json(account / old.name)['words'])} copied")


def copy_file(old: Path, new: Path) -> None:
    """Copy, wait for the disk, and compare what was read back from there with the original."""
    write_private(new, old.read_bytes())
    if digest(new) != digest(old):
        raise CannotAdopt(f"{old} was not copied correctly. Is the disk all right?")


def write_private(file: Path, content: bytes) -> None:
    """Write a file that only its owner may read, and wait until it is on the disk."""
    handle = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(handle, "wb") as opened:
        opened.write(content)
        opened.flush()
        os.fsync(opened.fileno())


def remember(account: Path, done: list[str], what: str) -> None:
    """Note that something was brought here."""
    if what not in done:
        done.append(what)
        write_private(account / STAGE / DONE, json.dumps(done).encode())
        (account / STAGE / DONE).rename(account / DONE)


def digest(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read_json(file: Path):
    return json.loads(file.read_text(encoding="utf-8"))
