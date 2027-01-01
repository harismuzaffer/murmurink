"""Bringing what was saved before there were accounts into the owner's account."""
import json
import shutil
import stat

import pytest

from murmurink.accounts import adopt as adopting
from murmurink.accounts.adopt import CannotAdopt, adopt
from murmurink.accounts.store import make_private_folder

ONE, TWO = "0123456789ab", "ba9876543210"


@pytest.fixture
def old(folder):
    """A made-up data folder of an older Murmurink."""
    for number, name in enumerate((ONE, TWO)):
        one = folder / "handwritings" / name
        one.mkdir(parents=True)
        (one / "ink.npz").write_bytes(b"ink" * 1000 + bytes([number]))
        (one / "profile.json").write_text('{"version": 1}')
        (one / "page_1.png").write_bytes(b"photo")
        (one / "meta.json").write_text(json.dumps(
            {"name": "خطي", "created": 5.0, "texts": ["secret text"], "revision": "abc"}, ensure_ascii=False))
    (folder / "handwritings" / f".{ONE}").mkdir()  # unfinished
    (folder / "handwritings" / "notes").mkdir()
    (folder / "words.json").write_text('{"words": [{"text": "Murmurink", "heard": []}]}')
    return folder


@pytest.fixture
def account(folder):
    make_private_folder(folder / "accounts" / "aa")
    return folder / "accounts" / "aa"


def contents(folder):
    return {str(file.relative_to(folder)): file.read_bytes() for file in folder.rglob("*") if file.is_file()}


def old_files(folder):
    return {name: content for name, content in contents(folder).items() if not name.startswith("accounts")}


def test_everything_is_copied_and_the_old_stays(old, account):
    before, checked, said = old_files(old), [], []
    adopt(old, account, lambda copy: checked.append((copy.name, sorted(file.name for file in copy.iterdir()))), said.append)
    assert old_files(old) == before
    assert checked == [(name, ["ink.npz", "meta.json", "profile.json"]) for name in (ONE, TWO)]
    new = contents(account)
    assert new.keys() == {f"handwritings/{name}/{file}" for name in (ONE, TWO)
                          for file in ("ink.npz", "meta.json", "profile.json")} | {"words.json", "adopted.json"}
    assert new[f"handwritings/{ONE}/ink.npz"] == before[f"handwritings/{ONE}/ink.npz"]
    assert new["words.json"] == before["words.json"]
    assert json.loads(new[f"handwritings/{ONE}/meta.json"]) == {"name": "خطي", "created": 5.0, "pages": 1, "revision": "abc"}
    assert all(stat.S_IMODE(file.stat().st_mode) == 0o600 for file in account.rglob("*") if file.is_file())
    assert "own words: 1 copied" in said


def test_repeating_changes_nothing_that_is_there(old, account):
    adopt(old, account, lambda copy: None, print)
    shutil.rmtree(account / "handwritings" / ONE)  # deleted by the user since
    (account / "handwritings" / TWO / "meta.json").write_text('{"name": "new name"}')
    (account / "words.json").write_text('{"words": []}')
    before = contents(account)
    adopt(old, account, lambda copy: pytest.fail("copied again"), print)
    assert contents(account) == before


def test_own_words_of_the_account_win(old, account):
    (account / "words.json").write_text('{"words": []}')
    adopt(old, account, lambda copy: None, print)
    assert (account / "words.json").read_text() == '{"words": []}'


def test_a_copy_that_cannot_be_used_is_not_moved(old, account):
    before = old_files(old)

    def refuse(copy):
        if copy.name == TWO:
            raise ValueError("bad")

    with pytest.raises(CannotAdopt, match=TWO):
        adopt(old, account, refuse, print)
    assert old_files(old) == before
    assert [path.name for path in (account / "handwritings").iterdir()] == [ONE]
    assert not (account / adopting.STAGE).exists()
    adopt(old, account, lambda copy: None, print)
    assert len(list((account / "handwritings").iterdir())) == 2


def test_a_bad_disk_is_noticed(old, account, monkeypatch):
    real = adopting.write_private
    monkeypatch.setattr(adopting, "write_private", lambda file, content: real(file, content[:-1] + b"?"))
    with pytest.raises(CannotAdopt, match="not copied correctly"):
        adopt(old, account, lambda copy: None, print)
    assert list((account / "handwritings").iterdir()) == []


class Crash(BaseException):
    """The program stops here."""


def test_a_crash_at_any_step_can_be_repaired_by_repeating(old, account, monkeypatch):
    """Whatever stands in the account's list after a crash is complete."""
    steps = 0
    while True:
        shutil.rmtree(account)
        make_private_folder(account)
        count = 0
        real = adopting.write_private

        def write(file, content):
            nonlocal count
            if count == steps:
                raise Crash
            count += 1
            real(file, content)

        with monkeypatch.context() as patched:
            patched.setattr(adopting, "write_private", write)
            try:
                adopt(old, account, lambda copy: None, print)
                finished = True
            except Crash:
                finished = False
        for one in (account / "handwritings").iterdir():
            assert {file.name for file in one.iterdir()} == {"ink.npz", "meta.json", "profile.json"}
        adopt(old, account, lambda copy: None, print)
        assert len(list((account / "handwritings").iterdir())) == 2 and (account / "words.json").exists()
        if finished:
            break
        steps += 1
    assert steps >= 8


def test_an_unfinished_replacement_is_not_guessed_at(old, account):
    (old / "handwritings" / f".{ONE}.new").mkdir()
    with pytest.raises(CannotAdopt, match="without --accounts"):
        adopt(old, account, lambda copy: None, print)
