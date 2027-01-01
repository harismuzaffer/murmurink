"""The photos and their texts are gone once learning has ended, from the memory too, and never reach the disk."""
import asyncio
import gc

import numpy as np
import pytest

from helpers import picture, place, wait_for_job
from murmurink.handwriting import PageProblem, stand_in
from murmurink.server import learning
from murmurink.server.app import tidy
from test_uploads import TEXT, form

SIZE = (1234, 901)  # no other picture in the tests has this


def photos_in_memory(uploaded: bytes) -> list[str]:
    """Which forms of the photo Python still holds."""
    gc.collect()
    found = []
    for one in gc.get_objects():
        # Arrays and bytes are not tracked themselves, so look into what may hold them.
        inside = one.values() if type(one) is dict else one if type(one) in (list, tuple) else ()
        for held in list(inside):
            if isinstance(held, np.ndarray) and SIZE[0] in held.shape and SIZE[1] in held.shape:
                found.append("decoded")
            elif type(held) is bytes and len(held) == len(uploaded) and held == uploaded:
                found.append("uploaded")
    return found


async def learn_unique(client):
    uploaded = picture(size=SIZE)
    job = await (await client.post("/api/learn", data=form(uploaded))).json()
    return uploaded, await wait_for_job(client, job["id"])


async def test_nothing_is_left_while_the_preview_is_shown(client, data):
    uploaded, job = await learn_unique(client)
    assert job["state"] == "ready"
    held = photos_in_memory(uploaded)
    assert held.count("uploaded") <= 1 and "decoded" not in held  # one is the test's own form
    current = place(client).learning.job
    assert (current.files, current.texts) == ([], [])
    await client.post(f"/api/learn/{job['id']}/save", json={"name": "خطي"})
    folder = data / "handwritings" / job["id"]
    assert {file.name for file in folder.iterdir()} == {"meta.json", "profile.json"}
    assert TEXT not in (folder / "meta.json").read_text()


@pytest.mark.parametrize("error", [PageProblem("unreadable_page", 1), RuntimeError("bug")])
async def test_nothing_is_left_after_a_problem(client, monkeypatch, error):
    """An exception remembers the variables of the functions it came from."""
    def refuse(pages, texts, progress):
        kept = pages
        raise error

    monkeypatch.setattr(stand_in, "learn", refuse)
    monkeypatch.setattr(learning.log, "exception", lambda *_: None)  # pytest keeps every logged exception
    uploaded, job = await learn_unique(client)
    assert job["state"] == "failed"
    error.__traceback__ = None  # held by this test, not by the app
    assert "decoded" not in photos_in_memory(uploaded)


async def test_nothing_is_left_when_a_second_page_is_bad(client):
    uploaded = picture(size=SIZE)
    job = await (await client.post("/api/learn", data=form(uploaded, b"not a picture"))).json()
    job = await wait_for_job(client, job["id"])
    assert (job["error"]["code"], job["error"]["page"]) == ("not_a_picture", 2)
    assert "decoded" not in photos_in_memory(uploaded)


async def test_a_forgotten_preview_is_dropped(client, monkeypatch):
    _, job = await learn_unique(client)
    await tidy(client.app)
    assert (await client.get(f"/api/learn/{job['id']}")).status == 200
    monkeypatch.setattr(learning, "PREVIEW_FORGOTTEN_AFTER", 0.1)
    await asyncio.sleep(0.2)
    await tidy(client.app)
    response = await client.post(f"/api/learn/{job['id']}/save", json={"name": "خطي"})
    assert (response.status, (await response.json())["code"]) == (404, "preview_gone")
    assert job["id"] not in place(client).inker.profiles
