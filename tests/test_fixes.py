"""Fixes during a dictation, and the user's own words. The finders here are stand-ins."""
import asyncio
import json
import time
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from helpers import add_handwriting
from murmurink.fixes import Fix, Heard, phrases as real_phrases, slips as real_slips
from murmurink.handwriting import stand_in
from murmurink.server import fixer
from murmurink.server.app import create_app
from murmurink.speech import Transcript
from murmurink.speech.stand_in import ScriptedEngine
from test_dictation import VOICE, use
from test_dictation_options import FATHA, StandInVowels, answers, listen


@dataclass(frozen=True)
class OwnWord:
    text: str
    heard: list


class Finder:
    """Replaces known words, and remembers what it was asked."""

    OwnWord = OwnWord

    def __init__(self, reason, known):
        self.reason, self.known = reason, known
        self.asked = []

    def find(self, words, language, own_words=None):
        self.asked.append((words, language, own_words))
        return [Fix(i, i + self.known[word.text][0], *self.known[word.text][1:], self.reason)
                for i, word in enumerate(words) if word.text in self.known]


@pytest.fixture
def phrases():
    return Finder("phrase", {"سلام": (2, "السلام عليكم ورحمة", True), "ربما": (1, "لعل", False)})


@pytest.fixture
def slips():
    return Finder("slip", {"أقصد": (2, "", True), "عليك": (1, "", True)})


@pytest.fixture
def vowels():
    return StandInVowels()


@pytest.fixture
async def client(aiohttp_client, data, vowels, phrases, slips):
    harakat = SimpleNamespace(installed=lambda: True, load=lambda: vowels)
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data, "", harakat, phrases, slips))
    client.session.headers["Origin"] = f"http://{client.host}:{client.port}"
    return client


def spoken(settled, newest=""):
    """A transcript with a word every half second."""
    words = settled.split()
    return Transcript(words, newest.split(), [(i / 2, i / 2 + 0.4) for i in range(len(words))])


async def messages(client, *transcripts, **wishes):
    """Everything the page gets for these transcripts."""
    use(client, answers(*transcripts))
    socket = await listen(client, **wishes)
    for _ in transcripts:
        await socket.send_bytes(VOICE)
        await asyncio.sleep(0.1)
    await socket.send_json({"type": "stop"})
    received = []
    while not (message := await socket.receive(timeout=5)).type.name.startswith("CLOS"):
        received.append(message.json())
    return received


def of_type(received, kind):
    return [message for message in received if message["type"] == kind]


def marked(received):
    """The words of each harakat message."""
    return [[(word["id"], word.get("part"), word["text"].rstrip(FATHA)) for word in message["words"]]
            for message in of_type(received, "harakat")]


async def test_fixes_follow_the_words(client, phrases, slips):
    received = await messages(client, spoken("قال سلام عليك", "ثم"), spoken("قال سلام عليك ثم ربما أقصد نعم"))
    fixes = of_type(received, "fix")
    assert [(m["from"], m["to"], m["text"], m["sure"], m["reason"]) for m in fixes] == [
        (1, 3, "السلام عليكم ورحمة", True, "phrase"), (4, 5, "لعل", False, "phrase"), (5, 7, "", True, "slip")]
    assert fixes[0]["words"] == [{"text": text, "ink": None} for text in ["السلام", "عليكم", "ورحمة"]]
    assert fixes[2]["words"] == []
    assert [word["text"] for word in of_type(received, "text")[0]["words"]] == ["قال", "سلام", "عليك", "ثم"]
    assert phrases.asked[0] == ([Heard("قال", 0, 0.4), Heard("سلام", 0.5, 0.9), Heard("عليك", 1, 1.4)], "ar", [])
    assert slips.asked[0][:2] == phrases.asked[0][:2]


async def test_a_fix_has_ink(client):
    choice = await add_handwriting(client)
    received = await messages(client, spoken("سلام عليك"), handwriting=choice)
    assert all(word["ink"]["src"] for word in of_type(received, "fix")[0]["words"])


async def test_only_the_last_part_is_searched_again(client, phrases):
    start = "كلمة " * 60
    received = await messages(client, spoken(start, "سلام عليك"), spoken(start + "سلام عليك"))
    assert [len(asked[0]) for asked in phrases.asked] == [60, 22]
    assert [(m["from"], m["to"]) for m in of_type(received, "fix")] == [(60, 62)]


async def test_no_fixes_when_the_page_does_not_want_them(client, phrases):
    assert not of_type(await messages(client, spoken("سلام عليك"), fixes=False), "fix")
    assert phrases.asked == []


@pytest.mark.parametrize("wish", [None, "yes", 1])
async def test_bad_wish(client, wish):
    socket = await listen(client, fixes=wish)
    assert (await socket.receive_json(timeout=5))["code"] == "bad_request"


async def test_harakat_for_the_words_after_sure_fixes(client):
    received = await messages(client, spoken("قال سلام عليك ربما أقصد كذا ثم"), harakat=True)
    assert marked(received) == [[(0, None, "قال"), (1, 0, "السلام"), (1, 1, "عليكم"), (1, 2, "ورحمة"),
                                 (3, None, "ربما"), (6, None, "ثم")]]
    kinds = [message["type"] for message in received]
    assert kinds.index("text") < kinds.index("fix") < kinds.index("harakat")


async def test_a_fix_of_words_that_have_harakat(client, phrases):
    phrases.find = lambda words, *_: [Fix(1, 3, "واحدة", True, "phrase")] if len(words) == 4 else []
    received = await messages(client, spoken("قال سلام لكم"), spoken("قال سلام لكم نعم"), harakat=True)
    assert marked(received) == [[(0, None, "قال"), (1, None, "سلام"), (2, None, "لكم")],
                                [(1, 0, "واحدة"), (3, None, "نعم")]]


async def test_a_finder_that_fails_harms_nothing(client, phrases):
    phrases.find = None
    received = await messages(client, spoken("قال أقصد كذا"), harakat=True)
    assert [m["reason"] for m in of_type(received, "fix")] == ["slip"]
    assert of_type(received, "harakat") and of_type(received, "text")[-1]["final"]


async def test_impossible_fixes_are_dropped(client, phrases):
    phrases.find = lambda *_: [Fix(1, 9, "نص", True, "phrase"), Fix(1, 1, "نص", True, "phrase")]
    assert not of_type(await messages(client, spoken("قال نعم")), "fix")


async def test_a_slow_finder_holds_up_nothing(client, phrases, monkeypatch):
    monkeypatch.setattr(fixer, "PATIENCE", 0.2)
    phrases.find = lambda *_: time.sleep(0.8) or []
    started = time.perf_counter()
    received = await messages(client, spoken("قال نعم"), harakat=True)
    assert of_type(received, "text")[-1]["final"] and of_type(received, "harakat")
    assert time.perf_counter() - started < 0.7


# --- The real finders, with words that settle one by one

@pytest.fixture
async def real_client(aiohttp_client, data):
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data, "", None, real_phrases, real_slips))
    client.session.headers["Origin"] = f"http://{client.host}:{client.port}"
    return client


@pytest.mark.parametrize("language, text, expected", [
    ("en", "I said asalamu alaykum to all of them", (2, 4, "Assalamu alaikum", True)),
    ("ar", "قال ذهبت إلى إلى البيت مساء", (3, 4, "", True)),
])
async def test_real_finders(real_client, language, text, expected):
    words = text.split()
    steps = [spoken(" ".join(words[:count]), " ".join(words[count:count + 2])) for count in range(len(words) + 1)]
    fixes = of_type(await messages(real_client, *steps, language=language), "fix")
    assert [(m["from"], m["to"], m["text"], m["sure"]) for m in fixes] == [expected]


# --- What the recogniser is told to expect

async def heard_with(client, **wishes):
    engine = answers(spoken("نعم"))
    use(client, engine)
    socket = await listen(client, **wishes)
    await socket.send_json({"type": "stop"})
    while not (await socket.receive(timeout=5)).type.name.startswith("CLOS"):
        pass
    return engine.expected


async def test_the_recogniser_expects_phrases_and_own_words(client):
    await client.put("/api/words", json={"words": [{"text": "Shahnawaz Khan"}, {"text": "شهناز"}]})
    english, arabic = await heard_with(client, language="en"), await heard_with(client)
    assert {"Assalamu alaikum", "alaikum", "Shahnawaz Khan", "Shahnawaz"} <= set(english)
    assert not {"شهناز", "peace", "Peace", "upon", "him"} & set(english)
    assert "شهناز" in arabic and "Shahnawaz Khan" not in arabic


async def test_nothing_is_expected_when_fixes_are_off(client):
    assert await heard_with(client, language="en", fixes=False) == []


# --- Own words

async def test_own_words_are_kept_and_used(client, data, phrases):
    assert await (await client.get("/api/words")).json() == {"words": []}
    words = [{"text": "  Assalamu   alaikum ", "heard": ["a salami", "salam"]}, {"text": "خطّ"}]
    tidy = [{"text": "Assalamu alaikum", "heard": ["a salami", "salam"]}, {"text": "خطّ", "heard": []}]
    response = await client.put("/api/words", json={"words": words})
    assert (response.status, await response.json()) == (200, {"words": tidy})
    assert json.loads((data / "words.json").read_text()) == {"words": tidy}
    assert await (await client.get("/api/words")).json() == {"words": tidy}
    await messages(client, spoken("نعم"))
    assert phrases.asked[-1][2] == [OwnWord("Assalamu alaikum", ["a salami", "salam"]), OwnWord("خطّ", [])]


async def test_own_words_survive_a_restart(aiohttp_client, client, data):
    await client.put("/api/words", json={"words": [{"text": "نص", "heard": []}]})
    again = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data))
    assert await (await again.get("/api/words")).json() == {"words": [{"text": "نص", "heard": []}]}


@pytest.mark.parametrize("content", ["", "{", "[]", '{"words": 5}', '{"words": [{"text": 7}]}'])
async def test_a_damaged_list_does_not_stop_the_app(aiohttp_client, data, content):
    data.mkdir()
    (data / "words.json").write_text(content)
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data))
    assert await (await client.get("/api/words")).json() == {"words": []}


@pytest.mark.parametrize("content, code", [
    ({}, "bad_request"), ([], "bad_request"), ({"words": "نص"}, "bad_request"), ({"words": ["نص"]}, "bad_request"),
    ({"words": [{"text": 5}]}, "bad_request"), ({"words": [{"text": "نص", "heard": "نص"}]}, "bad_request"),
    ({"words": [{"text": "نص", "heard": [None]}]}, "bad_request"),
    ({"words": [{"text": " "}]}, "bad_own_words"), ({"words": [{"text": "ن" * 61}]}, "bad_own_words"),
    ({"words": [{"text": "نص", "heard": ["ن"] * 11}]}, "bad_own_words"),
    ({"words": [{"text": "نص"}] * 501}, "bad_own_words"),
])
async def test_bad_own_words_are_refused(client, content, code):
    await client.put("/api/words", json={"words": [{"text": "نص"}]})
    response = await client.put("/api/words", json=content)
    assert (response.status, (await response.json())["code"]) == (400, code)
    assert (await (await client.get("/api/words")).json())["words"][0]["text"] == "نص"


async def test_a_full_disk_keeps_the_old_list(client, monkeypatch):
    def fail(*_):
        raise OSError("disk full")

    monkeypatch.setattr("murmurink.server.own_words.write_json", fail)
    response = await client.put("/api/words", json={"words": [{"text": "نص"}]})
    assert (response.status, (await response.json())["code"]) == (500, "storage_failed")
    assert await (await client.get("/api/words")).json() == {"words": []}


async def test_other_websites_cannot_change_own_words(client):
    response = await client.put("/api/words", json={"words": []}, headers={"Origin": "http://evil.example"})
    assert response.status == 403


async def test_each_language_is_searched_by_itself(client, phrases):
    words = "قال hello there سلام عليكم".split()
    times = [(i / 2, i / 2 + 0.4) for i in range(5)]
    languages = ["ar", "en", "en", "ar", "ar"]
    received = await messages(client, Transcript(words[:2], [], times[:2], languages[:2], "en"),
                              Transcript(words, [], times, languages, "ar"), notice=True)
    asked = [([word.text for word in heard], language) for heard, language, _ in phrases.asked]
    assert asked == [(["قال"], "ar"), (["hello"], "en"), (["hello", "there"], "en"), (["سلام", "عليكم"], "ar")]
    [fix] = [message for message in received if message["type"] == "fix"]
    assert (fix["from"], fix["to"], fix["text"]) == (3, 5, "السلام عليكم ورحمة")
