"""Helpers shared by the server tests."""
import asyncio
import io

from aiohttp import FormData
from PIL import Image, ImageDraw

from murmurink.server.app import PLACES
from murmurink.server.places import ONLY_ONE


def picture(kind="PNG", size=(1200, 900), blank=False, mode="L", **options) -> bytes:
    """An uploaded page: a few dark strokes on white."""
    image = Image.new(mode, size, "white")
    if not blank:
        ImageDraw.Draw(image).line((100, 100, size[0] - 100, 300), fill="black", width=9)
    file = io.BytesIO()
    image.save(file, kind, **options)
    return file.getvalue()


async def wait_for_job(client, job_id) -> dict:
    """Poll a learning job until it is over."""
    for _ in range(200):
        job = await (await client.get(f"/api/learn/{job_id}")).json()
        if job["state"] != "learning":
            return job
        await asyncio.sleep(0.02)
    raise AssertionError("learning never finished")


async def add_handwriting(client, name="خطي") -> str:
    """Upload, learn and save a handwriting; returns its id."""
    form = FormData()
    form.add_field("page", picture(), filename="page.png", content_type="image/png")
    form.add_field("text", "نص حكيم")
    job = await (await client.post("/api/learn", data=form)).json()
    assert (await wait_for_job(client, job["id"]))["state"] == "ready"
    response = await client.post(f"/api/learn/{job['id']}/save", json={"name": name})
    assert response.status == 201
    return (await response.json())["id"]


def place(client, account=ONLY_ONE):
    """What the server has for an account, or for the one user of an app without accounts."""
    return client.app[PLACES].places[account]
