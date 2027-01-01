"""Handwritings for English and Urdu beside those for Arabic: learning, the list, ink for the right words, and backups."""
import io
import json
import zipfile

import pytest
from aiohttp import FormData

from helpers import picture, wait_for_job
from murmurink.server.inker import is_writable
from murmurink.speech import Transcript
from test_dictation import VOICE, FakeEngine, dictate, use

MIXED = Transcript(["قال", "good", "17", "morning"], languages=["ar", "en", "en", "en"])


def form(language=None, text=""):
    form = FormData()
    if language:
        form.add_field("language", language)
    form.add_field("page", picture(), filename="page.png", content_type="image/png")
    form.add_field("text", text)
    return form


async def add_hand(client, language=None, text="") -> dict:
    """Learn and save a handwriting; returns what the page gets to know about it."""
    job = await (await client.post("/api/learn", data=form(language, text))).json()
    assert (await wait_for_job(client, job["id"]))["state"] == "ready"
    return await (await client.post(f"/api/learn/{job['id']}/save", json={"name": "Pen"})).json()


async def test_a_handwriting_says_its_language(client):
    added = [await add_hand(client), await add_hand(client, "ar", "نص"), await add_hand(client, "en", "Some text"),
             await add_hand(client, "ur", "ٹھیک ہے")]
    assert [one["language"] for one in added] == ["ar", "ar", "en", "ur"]
    assert await (await client.get("/api/handwritings")).json() == added


async def test_one_from_before_is_arabic(client, data):
    one = await add_hand(client)
    meta = data / "handwritings" / one["id"] / "meta.json"
    details = json.loads(meta.read_text())
    del details["language"]
    meta.write_text(json.dumps(details))
    assert await (await client.get("/api/handwritings")).json() == [one]


@pytest.mark.parametrize("language, text, code", [
    ("en", "نص", "text_mismatch"), ("ar", "Some text", "no_arabic"), ("ur", "Some text", "text_mismatch"),
    ("fr", "", "bad_request"), ("x" * 50, "", "bad_request"),
    ("é", "", "bad_request")])
async def test_wrong_languages_and_texts_are_refused(client, language, text, code):
    answer = await client.post("/api/learn", data=form(language, text))
    assert (await answer.json())["code"] == code


async def test_the_page_learns_what_can_be_learned(client):
    assert (await (await client.get("/api/abilities")).json())["hands"] == ["ar", "en", "ur"]


async def test_each_word_is_drawn_in_the_handwriting_of_its_language(client):
    arabic, english = [(await add_hand(client, language))["id"] for language in ("ar", "en")]

    async def drawn_in(**choice):
        use(client, FakeEngine(lambda _: None, MIXED))
        words = (await dictate(client, [VOICE], **{"notice": True} | choice)).words
        return [word["ink"] and word["ink"]["src"].split("/")[3] for word in words]

    assert await drawn_in(handwritings={"ar": arabic, "en": english}) == [arabic, english, english, english]
    assert await drawn_in(handwritings={"en": english}) == [None, english, english, english]
    assert await drawn_in(choice=arabic) == [arabic, None, None, None]  # an older page
    assert await drawn_in(handwritings={"ar": english, "en": arabic}) == [None, None, arabic, None]  # only digits are in both


async def test_without_notice_only_the_spoken_language_needs_a_handwriting(client):
    english = (await add_hand(client, "en"))["id"]
    use(client, FakeEngine(lambda _: None, Transcript(["good", "morning"])))
    page = await dictate(client, [VOICE], language="en", handwritings={"en": english, "ar": "000000000000"})
    assert all(word["ink"] for word in page.words)


@pytest.mark.parametrize("hands", [[], "x", {"en": None}, {"en": 5}])
async def test_other_forms_of_the_choice_are_refused(client, hands):
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwritings": hands})
    assert (await socket.receive_json(timeout=5))["code"] == "bad_request"


async def test_words_of_the_page_in_an_english_handwriting(client):
    one = await add_hand(client, "en")
    words = [{"text": text, "seed": 0} for text in ("Hello,", "سلام", "2026")]
    inks = await (await client.post(f"/api/handwritings/{one['id']}/words", json={"words": words})).json()
    assert [ink is not None for ink in inks] == [True, False, True]


@pytest.mark.parametrize("word, writable", [
    ("Hello,", True), ("don’t", True), ("café", True), ("2026", True), ("سلام", False), ("aب", False), ("привет", False)])
def test_letters_of_an_english_handwriting(word, writable):
    assert is_writable(word, "en") == writable


@pytest.mark.parametrize("word, writable", [
    ("ٹھیک", True), ("کی،", True), ("زکوٰۃ", True), ("۲۰۲۶", True), ("كيف", True), ("Hello", False), ("ټول", False)])
def test_letters_of_an_urdu_handwriting(word, writable):
    assert is_writable(word, "ur") == writable


async def test_urdu_words_are_drawn_in_the_urdu_handwriting(client):
    arabic, urdu = [(await add_hand(client, language))["id"] for language in ("ar", "ur")]
    engine = FakeEngine(lambda _: None, Transcript(["گھر", "میں"]))
    engine.languages = lambda: ["ar", "en", "ur"]
    use(client, engine)
    page = await dictate(client, [VOICE], language="ur", handwritings={"ar": arabic, "ur": urdu})
    assert [word["ink"]["src"].split("/")[3] for word in page.words] == [urdu, urdu]


async def test_a_backup_says_the_language(client):
    for language in ("ar", "en", "ur"):
        one = await add_hand(client, language)
        content = await (await client.get(f"/api/handwritings/{one['id']}/backup")).read()
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            assert json.loads(archive.read("meta.json")).get("language", "ar") == language
