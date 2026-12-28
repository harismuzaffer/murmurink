"""Learning a handwriting from uploads, good and bad."""
import asyncio
import io
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest
from aiohttp import FormData
from PIL import Image
from yarl import URL

from helpers import add_handwriting, picture, wait_for_job
from khatt.handwriting import stand_in
from khatt.server import app, handwritings, learning, uploads
from khatt.server.app import INKER, LEARNING

TEXT = "نص حكيم"


def form(*pages, texts=None, filename="page.png"):
    """The learning form with these files."""
    data = FormData()
    for page, text in zip(pages, texts or [TEXT] * len(pages), strict=True):
        data.add_field("page", page, filename=filename, content_type="image/png")
        data.add_field("text", text)
    return data


async def problem_with(client, data) -> dict:
    """Upload, and return the error, whether it comes at once or while learning."""
    response = await client.post("/api/learn", data=data)
    body = await response.json()
    if response.status == 202:
        body = (await wait_for_job(client, body["id"]))["error"]
    assert body, "the upload was accepted"
    return body


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "WEBP"])
async def test_good_pictures(client, kind):
    job = await (await client.post("/api/learn", data=form(picture(kind)))).json()
    assert await wait_for_job(client, job["id"]) == {"id": job["id"], "state": "ready", "progress": 1.0, "error": None}


@pytest.mark.parametrize("content, code", [
    (b"", "empty_file"),
    (b"\xff\xd8\xff\xe0 not really a jpeg", "not_a_picture"),
    (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "not_a_picture"),
    (b"%PDF-1.7", "not_a_picture"),
    (picture("GIF"), "not_a_picture"),
    (picture("TIFF"), "not_a_picture"),
    (picture("PNG")[:-700], "damaged_picture"),
    (picture(size=(400, 300)), "picture_too_small"),
    (picture(blank=True), "blank_page"),
])
async def test_bad_pictures(client, content, code):
    assert (await problem_with(client, form(content)))["code"] == code


async def test_problem_names_the_page(client):
    problem = await problem_with(client, form(picture(), picture(blank=True)))
    assert (problem["code"], problem["page"]) == ("blank_page", 2)


async def test_huge_file(client, monkeypatch):
    monkeypatch.setattr(uploads, "MAX_FILE_BYTES", 100_000)
    assert (await problem_with(client, form(b"x" * 300_000)))["code"] == "file_too_big"


async def test_picture_with_too_many_pixels_is_not_decoded(client, monkeypatch):
    """A small file that unpacks to a giant picture."""
    bomb = io.BytesIO()
    Image.new("1", (12_000, 12_000)).save(bomb, "PNG")
    monkeypatch.setattr(Image.Image, "load", lambda self: pytest.fail("decoded"))
    assert len(bomb.getvalue()) < 100_000
    assert (await problem_with(client, form(bomb.getvalue())))["code"] == "picture_too_large"


async def test_too_many_pages(client):
    assert (await problem_with(client, form(*[picture()] * 9)))["code"] == "too_many_pages"


@pytest.mark.parametrize("text, code", [
    ("hello", "no_arabic"), ("ا" * 6000, "text_too_long"),
])
async def test_bad_text(client, text, code):
    assert (await problem_with(client, form(picture(), texts=[text])))["code"] == code


@pytest.mark.parametrize("text", ["", " \n "])
async def test_a_page_needs_no_text(client, text):
    response = await client.post("/api/learn", data=form(picture(), texts=[text]))
    assert response.status == 202


async def test_broken_forms(client):
    assert (await problem_with(client, {"page": "x"}))["code"] == "bad_request"
    only_text = FormData()
    only_text.add_field("text", TEXT, content_type="text/plain")
    assert (await problem_with(client, only_text))["code"] == "no_pages"
    no_text = FormData()
    no_text.add_field("page", picture(), filename="a.png")
    assert (await problem_with(client, no_text))["code"] == "bad_request"
    headers = {"Content-Type": "multipart/form-data; boundary=x"}
    response = await client.post("/api/learn", data=b"garbage", headers=headers)
    assert response.status == 400


async def test_file_name_is_ignored(client, data):
    """A file name that tries to leave the folder changes nothing."""
    upload = form(picture(), filename="../../../../evil.png")
    job = await (await client.post("/api/learn", data=upload)).json()
    await wait_for_job(client, job["id"])
    await client.post(f"/api/learn/{job['id']}/save", json={"name": "../../evil"})
    names = {str(path.relative_to(data.parent)) for path in data.parent.rglob("*") if path.is_file()}
    folder = f"data/handwritings/{job['id']}"
    assert names == {"data/.gitignore", f"{folder}/meta.json", f"{folder}/page_1.png", f"{folder}/profile.json"}


async def test_phone_photo_is_turned_upright(client, data):
    exif = Image.Exif()
    exif[0x0112] = 6  # taken with the phone on its side
    page = uploads.decode_page(picture("JPEG", size=(1200, 900), exif=exif), 1)
    assert page.shape == (1200, 900)


def test_transparent_background_becomes_white():
    page = uploads.decode_page(picture_with_transparency(), 1)
    assert page.min() == 255


def picture_with_transparency():
    file = io.BytesIO()
    Image.new("RGBA", (900, 900), (0, 0, 0, 0)).save(file, "PNG")
    return file.getvalue()


async def test_new_upload_replaces_the_running_one(client, monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 1)
    first = await (await client.post("/api/learn", data=form(picture()))).json()
    second = await (await client.post("/api/learn", data=form(picture()))).json()
    assert (await client.get(f"/api/learn/{first['id']}")).status == 404
    assert (await wait_for_job(client, second["id"]))["state"] == "ready"


async def test_unexpected_failure_is_explained(client, monkeypatch):
    def explode(*_):
        raise RuntimeError("bug")

    monkeypatch.setattr(stand_in, "learn", explode)
    assert (await problem_with(client, form(picture())))["code"] == "learning_failed"


async def test_preview_then_discard(client):
    job = await (await client.post("/api/learn", data=form(picture()))).json()
    await wait_for_job(client, job["id"])
    words = f"/api/handwritings/{job['id']}/words"
    body = {"words": [{"text": "كلمة", "seed": 0}]}
    ink = (await (await client.post(words, json=body)).json())[0]
    assert (await client.get(ink["src"])).content_type == "image/png"
    assert await (await client.get("/api/handwritings")).json() == []  # not saved yet
    assert (await client.delete(f"/api/learn/{job['id']}")).status == 204
    assert (await client.post(words, json=body)).status == 404


async def test_rename_delete_and_bad_names(client, data):
    one = await add_handwriting(client)
    for name in ["", "   ", "x" * 41, None, 5]:
        assert (await (await client.patch(f"/api/handwritings/{one}", json={"name": name})).json())["code"] == "bad_name"
    renamed = await (await client.patch(f"/api/handwritings/{one}", json={"name": "  جديد \n"})).json()
    assert renamed["name"] == "جديد"
    assert json.loads((data / "handwritings" / one / "meta.json").read_text())["texts"] == [TEXT]
    assert (await client.delete(f"/api/handwritings/{one}")).status == 204
    assert not (data / "handwritings" / one).exists()
    assert (await client.delete(f"/api/handwritings/{one}")).status == 404


@pytest.mark.parametrize("bad_id", ["..", "%2e%2e", "..%2f..", "0123456789ab", "ABCDEF012345", "a" * 500])
async def test_ids_cannot_leave_the_folder(client, data, bad_id):
    (data / "meta.json").write_text("{}")  # what "handwritings/.." would find
    for path in [f"/api/handwritings/{bad_id}", f"/api/handwritings/{bad_id}/ink.png?word=%D8%A7&seed=0"]:
        method = client.get if "ink" in path else client.delete
        assert (await method(URL(path, encoded=True))).status in (404, 405)
    assert (data / "meta.json").exists()


async def test_damaged_handwriting_is_skipped(client, data):
    good = await add_handwriting(client)
    broken = data / "handwritings" / "0123456789ab"
    broken.mkdir()
    (broken / "meta.json").write_text("{")
    assert [one["id"] for one in await (await client.get("/api/handwritings")).json()] == [good]


async def test_word_that_cannot_be_drawn_is_left_out(client, monkeypatch):
    one = await add_handwriting(client)
    quick = stand_in.FontProfile.draw_word

    def draw(self, word, seed):
        if word == "🙂":
            raise ValueError("nothing to draw")
        return quick(self, word, seed)

    monkeypatch.setattr(stand_in.FontProfile, "draw_word", draw)
    words = [{"text": "نص", "seed": 0}, {"text": "🙂", "seed": 0}]
    response = await client.post(f"/api/handwritings/{one}/words", json={"words": words})
    drawn, missing = await response.json()
    assert drawn and missing is None


async def test_handwriting_saved_in_an_old_form(client, data):
    """The method refuses it; the user is told what to do."""
    one = await add_handwriting(client)
    client.app[INKER].forget(one)
    (data / "handwritings" / one / "profile.json").write_text("{}")
    response = await client.post(f"/api/handwritings/{one}/words", json={"words": []})
    assert (await response.json())["code"] == "unreadable_handwriting"


async def test_missing_reader_is_explained(client, monkeypatch):
    def fail(*_):
        raise FileNotFoundError("weights")

    monkeypatch.setattr(stand_in, "learn", fail)
    problem = await problem_with(client, form(picture()))
    assert problem["code"] == "reader_missing" and "khatt.handwriting.download" in problem["message"]


async def test_dictation_and_learning_exclude_each_other(client, monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 2)
    job = await (await client.post("/api/learn", data=form(picture()))).json()
    socket = await client.ws_connect("/ws/dictate")
    assert (await socket.receive_json(timeout=5))["code"] == "learning_now"
    await client.delete(f"/api/learn/{job['id']}")
    socket = await client.ws_connect("/ws/dictate")  # cancelling makes room at once
    await socket.send_json({"type": "start", "handwriting": None})
    response = await client.post("/api/learn", data=form(picture()))
    assert (response.status, (await response.json())["code"]) == (409, "listening_now")
    await socket.close()


async def test_learning_stops_when_the_page_is_gone(client, monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 5)
    monkeypatch.setattr(learning, "FORGOTTEN_AFTER", 0.2)
    await client.post("/api/learn", data=form(picture()))
    await asyncio.wait_for(client.app[LEARNING].task, 2)
    assert not client.app[LEARNING].is_running


async def test_crash_while_drawing_costs_one_word_only(client, monkeypatch):
    one = await add_handwriting(client)
    quick = stand_in.FontProfile.draw_word

    def draw(self, word, seed):
        if word == "خلل":
            raise RuntimeError("bug")
        return quick(self, word, seed)

    monkeypatch.setattr(stand_in.FontProfile, "draw_word", draw)
    words = [{"text": "خلل", "seed": 0}, {"text": "نص", "seed": 0}]
    response = await client.post(f"/api/handwritings/{one}/words", json={"words": words})
    missing, drawn = await response.json()
    assert missing is None and drawn


async def test_page_that_comes_back_late_hears_that_learning_stopped(client, monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 5)
    monkeypatch.setattr(learning, "FORGOTTEN_AFTER", 0.2)
    job = await (await client.post("/api/learn", data=form(picture()))).json()
    await asyncio.wait_for(client.app[LEARNING].task, 2)
    job = await (await client.get(f"/api/learn/{job['id']}")).json()
    assert (job["state"], job["error"]["code"]) == ("failed", "learning_stopped")


async def test_dictation_started_during_the_upload_wins(client, monkeypatch):
    read_form = uploads.read_form
    sockets = []

    async def slow_upload(*given):
        sockets.append(await client.ws_connect("/ws/dictate"))
        return await read_form(*given)

    monkeypatch.setattr(app, "read_form", slow_upload)
    response = await client.post("/api/learn", data=form(picture()))
    assert (response.status, (await response.json())["code"]) == (409, "listening_now")
    await sockets[0].close()


def test_16_bit_scan_keeps_its_ink():
    scan = np.full((900, 900), 60000, np.uint16)
    scan[400:420, 100:800] = 8000
    file = io.BytesIO()
    Image.fromarray(scan).save(file, "PNG")
    page = uploads.decode_page(file.getvalue(), 1)
    assert (page[0, 0], page[410, 400]) == (233, 31)


def explode(*_, **__):
    raise OSError("disk")


async def test_delete_that_fails_halfway_is_completed_at_the_next_start(client, data, monkeypatch):
    one = await add_handwriting(client)
    with monkeypatch.context() as broken:
        broken.setattr(shutil, "rmtree", explode)
        response = await client.delete(f"/api/handwritings/{one}")
        assert (response.status, (await response.json())["code"]) == (500, "storage_failed")
    assert await (await client.get("/api/handwritings")).json() == []
    handwritings.Handwritings(data, stand_in)  # the next start
    assert list((data / "handwritings").iterdir()) == []


async def test_start_leaves_other_hidden_folders_alone(data):
    (data / "handwritings" / ".mine").mkdir(parents=True)
    (data / "handwritings" / ".0123456789ab").mkdir()
    handwritings.Handwritings(data, stand_in)
    assert [path.name for path in (data / "handwritings").iterdir()] == [".mine"]


async def test_failed_rename_is_explained_and_keeps_the_old_name(client, data, monkeypatch):
    """A crash just before the new file takes its place must leave the old one whole."""
    one = await add_handwriting(client)
    monkeypatch.setattr(os, "replace", explode)
    response = await client.patch(f"/api/handwritings/{one}", json={"name": "جديد"})
    assert (response.status, (await response.json())["code"]) == (500, "storage_failed")
    assert json.loads((data / "handwritings" / one / "meta.json").read_text())["name"] == "خطي"


async def learned(client):
    """The id of a handwriting that is ready to be saved."""
    job = await (await client.post("/api/learn", data=form(picture()))).json()
    await wait_for_job(client, job["id"])
    return job["id"]


@pytest.mark.parametrize("error", [OSError, RuntimeError])
async def test_failed_save_leaves_no_photos(client, data, monkeypatch, error):
    def fail(*_):
        raise error("bug")

    one = await learned(client)
    monkeypatch.setattr(handwritings, "write_json", fail)
    response = await client.post(f"/api/learn/{one}/save", json={"name": "خطي"})
    assert (await response.json())["code"] == "storage_failed"
    assert list((data / "handwritings").iterdir()) == []


async def test_unfinished_handwriting_is_never_listed(client, data, monkeypatch):
    listed = []
    write_json = handwritings.write_json

    def look_then_write(path, content):
        write_json(path, content)
        listed.extend(handwritings.Handwritings.all(store))

    store = client.app[app.HANDWRITINGS]
    monkeypatch.setattr(handwritings, "write_json", look_then_write)
    await add_handwriting(client)
    assert listed == []
    assert len(store.all()) == 1


async def test_second_click_does_not_save_twice(client, monkeypatch):
    one = await learned(client)
    saves = []
    add = handwritings.Handwritings.add
    monkeypatch.setattr(handwritings.Handwritings, "add", lambda *given: saves.append(1) or add(*given))
    answers = await asyncio.gather(*[client.post(f"/api/learn/{one}/save", json={"name": "خطي"}) for _ in range(2)])
    assert sorted(answer.status for answer in answers) in ([201, 404], [201, 409])
    assert len(saves) == 1


async def test_files_are_on_the_disk_before_the_handwriting_appears(client, data, monkeypatch):
    flushed = []
    fsync = os.fsync

    def note(handle):
        flushed.append(Path(os.readlink(f"/proc/self/fd/{handle}")))
        fsync(handle)

    monkeypatch.setattr(os, "fsync", note)
    one = await add_handwriting(client)
    unfinished = data / "handwritings" / f".{one}"
    assert {unfinished / name for name in ("page_1.png", "profile.json", "meta.json")} <= set(flushed)
    assert flushed[-1] == data / "handwritings"
