"""Handwritings from before Murmurink stopped keeping photos, and from before it stopped replacing them."""
import json

from helpers import add_handwriting, picture, place
from murmurink.handwriting import stand_in
from murmurink.server.handwritings import Handwritings

WORDS = {"words": [{"text": "كلمة", "seed": 0}]}


def make_old(folder, revision=""):
    """What an older Murmurink would have written: photos, their texts, and perhaps the mark of a replacement."""
    details = json.loads((folder / "meta.json").read_text())
    del details["pages"]
    details |= {"texts": ["نص", ""]} | ({"revision": revision} if revision else {})
    (folder / "meta.json").write_text(json.dumps(details))
    for number in (1, 2):
        (folder / f"page_{number}.png").write_bytes(picture())


def files(folder):
    return {path.name: path.read_bytes() for path in folder.iterdir()}


async def test_one_with_photos_keeps_working_and_keeps_them(client, data):
    one = await add_handwriting(client)
    folder = data / "handwritings" / one
    make_old(folder, "0123456789ab")
    place(client).inker.forget(one)  # as after a restart
    before = files(folder)
    [listed] = await (await client.get("/api/handwritings")).json()
    assert (listed["id"], listed["pages"]) == (one, 2)
    [ink] = await (await client.post(f"/api/handwritings/{one}/words", json=WORDS)).json()
    assert "revision=0123456789ab" in ink["src"]
    assert (await client.get(ink["src"])).status == 200
    assert (await client.get(ink["src"].replace("0123456789ab", ""))).status == 404
    Handwritings(data, stand_in)  # the next start
    assert files(folder) == before
    renamed = await (await client.patch(f"/api/handwritings/{one}", json={"name": "جديد"})).json()
    assert (renamed["name"], renamed["pages"]) == ("جديد", 2)
    assert files(folder).keys() == before.keys()
    assert (await client.delete(f"/api/handwritings/{one}")).status == 204
    assert not folder.exists()  # with its photos: that is what the user asked for


async def test_replacement_that_a_crash_held_up_is_finished(client, data):
    one = await add_handwriting(client)
    folder = data / "handwritings" / one
    old = files(folder)
    new = folder.with_name(f".{one}.new")
    folder.rename(new)
    (folder.with_name(f".{one}")).mkdir()
    store = Handwritings(data, stand_in)
    assert [path.name for path in folder.parent.iterdir()] == [one]
    assert files(folder) == old and store.load(one)


async def test_routes_that_changed_a_handwriting_are_gone(client):
    one = await add_handwriting(client)
    assert (await client.post(f"/api/handwritings/{one}/pages")).status == 404
    assert (await client.post(f"/api/learn/{one}/replace")).status == 404
