"""Adding pages to a saved handwriting: learning again from all pages, and replacing it safely."""
import asyncio
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np
import pytest

from helpers import add_handwriting, picture, wait_for_job
from khatt.handwriting import PageProblem, stand_in
from khatt.server import handwritings
from khatt.server.app import INKER
from khatt.server.handwritings import Handwritings
from khatt.server.problems import Problem
from test_uploads import form

FIRST = picture()  # what add_handwriting uploads
SECOND = picture(size=(1000, 1400))
WORDS = {"words": [{"text": "كلمة", "seed": 0}]}


@pytest.fixture(autouse=True)
def hand_shows_its_pages(monkeypatch):
    """The stand-in picks one of four fonts, so two versions could look the same. Here they never do."""
    learn = stand_in.learn

    def learn_and_choose(pages, texts, progress):
        learn(pages, texts, progress)
        return stand_in.FontProfile(stand_in.FONTS[len(pages) % 2])

    monkeypatch.setattr(stand_in, "learn", learn_and_choose)


async def improve(client, one, *pages, texts=None):
    """Learn a saved handwriting with more pages; returns the finished job."""
    response = await client.post(f"/api/handwritings/{one}/pages", data=form(*pages, texts=texts))
    body = await response.json()
    assert response.status == 202, body
    return await wait_for_job(client, body["id"])


async def replace(client, job):
    response = await client.post(f"/api/learn/{job['id']}/replace")
    return response.status, await response.json()


async def ink(client, one):
    """The reference and the picture of one word."""
    [reference] = await (await client.post(f"/api/handwritings/{one}/words", json=WORDS)).json()
    return reference, await (await client.get(reference["src"])).read()


async def listed(client):
    return await (await client.get("/api/handwritings")).json()


def files(folder):
    """The content of every file in a folder."""
    return {path.name: path.read_bytes() for path in folder.iterdir()}


async def test_new_version_is_learned_from_all_pages_and_keeps_id_and_name(client, data, monkeypatch):
    one = await add_handwriting(client, "خطي")
    seen = []
    learn = stand_in.learn
    monkeypatch.setattr(stand_in, "learn", lambda pages, texts, progress: (
        seen.append(([page.shape for page in pages], texts)), learn(pages, texts, progress))[1])
    folder = data / "handwritings" / one
    first_page = (folder / "page_1.png").read_bytes()
    old, old_picture = await ink(client, one)
    before = files(folder)

    job = await improve(client, one, SECOND, texts=[""])
    assert seen == [([(900, 1200), (1400, 1000)], ["نص حكيم", ""])]
    assert files(folder) == before and await ink(client, one) == (old, old_picture)  # still the old version

    status, saved = await replace(client, job)
    assert (status, saved["id"], saved["name"], saved["pages"], saved["has_photos"]) == (200, one, "خطي", 2, True)
    assert await listed(client) == [saved]
    assert (folder / "page_1.png").read_bytes() == first_page
    assert json.loads((folder / "meta.json").read_text())["texts"] == ["نص حكيم", ""]
    new, new_picture = await ink(client, one)
    assert new["src"] != old["src"] and new_picture != old_picture
    assert [path.name for path in (data / "handwritings").iterdir()] == [one]

    client.app[INKER].forget(one)  # as after a restart
    assert await ink(client, one) == (new, new_picture)


async def test_old_ink_address_does_not_bring_new_ink(client):
    one = await add_handwriting(client)
    old, _ = await ink(client, one)
    await replace(client, await improve(client, one, SECOND))
    assert (await client.get(old["src"])).status == 404


async def test_word_waiting_for_its_ink_during_the_replacement_gets_the_new_one(client):
    one = await add_handwriting(client)
    await client.app[INKER].open(one)
    job = await improve(client, one, SECOND)
    client.app[INKER].thread.submit(time.sleep, 0.3)  # so that both wait: first the replacement, then the word
    replacing = asyncio.create_task(replace(client, job))
    await asyncio.sleep(0.1)
    during = await ink(client, one)
    await replacing
    assert during == await ink(client, one)
    assert f"revision={job['id']}" in during[0]["src"]


async def test_keeping_the_old_version(client, data):
    one = await add_handwriting(client)
    before = files(data / "handwritings" / one)
    job = await improve(client, one, SECOND)
    assert (await client.delete(f"/api/learn/{job['id']}")).status == 204
    assert files(data / "handwritings" / one) == before
    assert (await replace(client, job))[0] == 404


async def test_saved_pages_count_towards_the_limit(client):
    one = await add_handwriting(client)
    response = await client.post(f"/api/handwritings/{one}/pages", data=form(*[SECOND] * 8))
    problem = await response.json()
    assert (problem["code"], problem["room"]) == ("too_many_new", 7)
    assert "At most 7 new" in problem["message"]
    _, saved = await replace(client, await improve(client, one, *[SECOND] * 7))
    assert saved["pages"] == 8
    response = await client.post(f"/api/handwritings/{one}/pages", data=form(SECOND))
    assert (await response.json())["code"] == "no_room"


async def test_problem_names_the_right_page(client, monkeypatch):
    one = await add_handwriting(client)
    blank = picture(blank=True)
    # The saved page is page 1, so the second new photo is page 3.
    problem = (await improve(client, one, SECOND, blank))["error"]
    assert (problem["code"], problem["page"], "saved" in problem) == ("blank_page", 3, False)
    problem = (await improve(client, one, SECOND, b"not a picture"))["error"]
    assert (problem["code"], problem["page"]) == ("not_a_picture", 3)
    response = await client.post(f"/api/handwritings/{one}/pages", data=form(SECOND, texts=["hello"]))
    problem = await response.json()
    assert (problem["code"], problem["page"]) == ("no_arabic", 2)

    def refuse(*_):
        raise PageProblem("unreadable_page", 1)

    monkeypatch.setattr(stand_in, "learn", refuse)
    problem = (await improve(client, one, SECOND))["error"]
    assert (problem["page"], problem["saved"]) == (1, True)


async def test_without_its_photos_it_cannot_be_improved(client, data):
    one = await add_handwriting(client)
    (data / "handwritings" / one / "page_1.png").unlink()
    assert (await listed(client))[0]["has_photos"] is False
    response = await client.post(f"/api/handwritings/{one}/pages", data=form(SECOND))
    assert (response.status, (await response.json())["code"]) == (409, "photos_missing")


async def test_damaged_photo_stops_the_learning(client, data):
    one = await add_handwriting(client)
    page = data / "handwritings" / one / "page_1.png"
    page.write_bytes(page.read_bytes()[:-700])
    assert (await improve(client, one, SECOND))["error"]["code"] == "photos_missing"


async def test_renamed_in_another_tab_meanwhile(client):
    one = await add_handwriting(client)
    job = await improve(client, one, SECOND)
    await client.patch(f"/api/handwritings/{one}", json={"name": "جديد"})
    assert (await replace(client, job))[1]["name"] == "جديد"


async def test_deleted_in_another_tab_meanwhile(client, data):
    one = await add_handwriting(client)
    job = await improve(client, one, SECOND)
    await client.delete(f"/api/handwritings/{one}")
    status, problem = await replace(client, job)
    assert (status, problem["code"]) == (404, "not_found")
    assert list((data / "handwritings").iterdir()) == []  # it must not come back, nor leave photos
    response = await client.post(f"/api/handwritings/{one}/pages", data=form(SECOND))
    assert (await response.json())["code"] == "not_found"


async def test_not_while_somebody_dictates(client):
    one = await add_handwriting(client)
    job = await improve(client, one, SECOND)
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": one})
    await asyncio.sleep(0.05)
    assert (await replace(client, job))[1]["code"] == "listening_now"
    response = await client.post(f"/api/handwritings/{one}/pages", data=form(SECOND))
    assert (await response.json())["code"] == "listening_now"
    await socket.close()
    await asyncio.sleep(0.05)
    assert (await replace(client, job))[0] == 200  # the learned version was not lost


async def test_save_and_replace_are_not_mixed_up(client):
    one = await add_handwriting(client)
    job = await improve(client, one, SECOND)
    response = await client.post(f"/api/learn/{job['id']}/save", json={"name": "خطي"})
    assert (await response.json())["code"] == "bad_request"
    new = await (await client.post("/api/learn", data=form(FIRST))).json()
    await wait_for_job(client, new["id"])
    assert (await replace(client, new))[1]["code"] == "bad_request"


# --- Failures while replacing

def explode(*_, **__):
    raise OSError("disk")


@pytest.mark.parametrize("broken", ["write_folder", "write_json", "flush"])
async def test_full_disk_keeps_the_old_version_and_the_new_one_can_be_tried_again(client, data, monkeypatch, broken):
    one = await add_handwriting(client)
    before = files(data / "handwritings" / one)
    job = await improve(client, one, SECOND)
    with monkeypatch.context() as full:
        full.setattr(handwritings, broken, explode)
        assert (await replace(client, job))[1]["code"] == "storage_failed"
    assert files(data / "handwritings" / one) == before
    assert [path.name for path in (data / "handwritings").iterdir()] == [one]
    assert (await replace(client, job))[0] == 200


class Crash(BaseException):
    """The program or the computer stops: nothing after this line runs, not even error handling."""


def steps_of_a_replacement(monkeypatch, crash_at):
    """Count the changes to the folder of handwritings, and crash instead of making change number `crash_at`."""
    count = {"steps": 0}

    def counted(action):
        def act(*given, **options):
            if count["steps"] == crash_at:
                raise Crash
            count["steps"] += 1
            return action(*given, **options)
        return act

    monkeypatch.setattr(Path, "rename", counted(Path.rename))
    monkeypatch.setattr(Path, "mkdir", counted(Path.mkdir))
    monkeypatch.setattr(os, "replace", counted(os.replace))
    monkeypatch.setattr(shutil, "rmtree", counted(shutil.rmtree))
    return count


async def test_crash_at_any_step_leaves_one_complete_version(client, data, tmp_path, monkeypatch):
    one = await add_handwriting(client)
    await improve(client, one, SECOND)
    page = stand_in.FontProfile(stand_in.FONTS[0])
    original = data / "handwritings"
    old = files(original / one)
    pages = [np.full((900, 900), number, "uint8") for number in (1, 2)]
    outcomes = []
    for crash_at in range(20):
        copy = tmp_path / f"crash_{crash_at}"
        shutil.copytree(data, copy)
        store = Handwritings(copy, stand_in)
        with monkeypatch.context() as patched:
            count = steps_of_a_replacement(patched, crash_at)
            try:
                store.replace(one, "0123456789ab", page, pages, ["أ", "ب"])
                finished = True
            except Crash:
                finished = False
        store = Handwritings(copy, stand_in)  # the next start
        assert [path.name for path in (copy / "handwritings").iterdir()] == [one], crash_at
        [found] = store.all()
        assert found["has_photos"] and store.load(one)
        is_old = files(copy / "handwritings" / one) == old
        assert is_old or (found["pages"], found["revision"]) == (2, "0123456789ab"), crash_at
        outcomes.append("old" if is_old else "new")
        if finished:
            break
    assert finished and count["steps"] >= 6
    assert outcomes == sorted(outcomes, reverse=True)  # first always the old version, later always the new one
    assert set(outcomes) == {"old", "new"}


def fail_on(monkeypatch, *names):
    """Let renames to these names fail."""
    rename = Path.rename

    def limited(self, target):
        if Path(target).name in names:
            raise OSError("no")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", limited)


async def test_new_version_that_cannot_move_in_puts_the_old_one_back(client, data, monkeypatch):
    one = await add_handwriting(client)
    old = files(data / "handwritings" / one)
    job = await improve(client, one, SECOND)
    rename = Path.rename

    def refuse_the_new_one(self, target):
        if self.name.endswith(".new") and Path(target).name == one:
            raise OSError("no")
        return rename(self, target)

    with monkeypatch.context() as broken:
        broken.setattr(Path, "rename", refuse_the_new_one)
        assert (await replace(client, job))[1]["code"] == "storage_failed"
    assert files(data / "handwritings" / one) == old
    assert [path.name for path in (data / "handwritings").iterdir()] == [one]


async def test_if_nothing_can_move_both_versions_are_kept_for_the_next_start(client, data, monkeypatch):
    one = await add_handwriting(client)
    job = await improve(client, one, SECOND)
    with monkeypatch.context() as broken:
        fail_on(broken, one)
        assert (await replace(client, job))[1]["code"] == "storage_failed"
        Handwritings(data, stand_in)  # a start that cannot repair it either
        assert {path.name for path in (data / "handwritings").iterdir()} == {f".{one}", f".{one}.new"}
    store = Handwritings(data, stand_in)
    assert [path.name for path in (data / "handwritings").iterdir()] == [one]
    assert store.all()[0]["pages"] == 2


async def test_second_click_replaces_only_once(client):
    one = await add_handwriting(client)
    job = await improve(client, one, SECOND)
    answers = await asyncio.gather(replace(client, job), replace(client, job))
    assert sorted(status for status, _ in answers) in ([200, 404], [200, 409])


def test_unknown_id(data):
    with pytest.raises(Problem):
        Handwritings(data, stand_in).count_pages("../../etc")
