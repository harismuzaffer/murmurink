"""Languages and harakat in a dictation, and the requests that belong to them."""
import asyncio
import time
from types import SimpleNamespace

import pytest

from helpers import add_handwriting
from murmurink.handwriting import stand_in
from murmurink.server import dictation
from murmurink.server.app import HARAKAT, TURNS, create_app
from murmurink.server.inker import is_writable
from murmurink.speech import Transcript
from murmurink.speech.stand_in import ScriptedEngine
from test_dictation import VOICE, FakeEngine, Page, dictate, use

FATHA = "\u064e"


class StandInVowels:
    """Puts a fatha on the last letter of every word."""

    def __init__(self):
        self.asked = []
        self.seconds = 0

    def add(self, words):
        self.asked.append(words)
        time.sleep(self.seconds)
        return [word + FATHA for word in words]


@pytest.fixture
def vowels():
    return StandInVowels()


@pytest.fixture
async def marking_client(aiohttp_client, data, vowels):
    """The app with a stand-in for murmurink.harakat."""
    module = SimpleNamespace(installed=lambda: True, load=lambda: vowels)
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data, harakat=module))
    client.session.headers["Origin"] = f"http://{client.host}:{client.port}"
    return client


def answers(*transcripts):
    """An engine that gives these transcripts one after the other, then nothing new."""
    rest = iter(transcripts)
    return FakeEngine(lambda _: next(rest, None), transcripts[-1])


async def listen(client, **wishes):
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None, **wishes})
    return socket


async def harakat_messages(socket):
    """Everything until the connection closes, by type."""
    messages = []
    while not (message := await socket.receive(timeout=5)).type.name.startswith("CLOS"):
        messages.append(message.json())
    return [m for m in messages if m["type"] == "harakat"], [m for m in messages if m["type"] == "text"]


# --- What the page asks for

@pytest.mark.parametrize("wishes, language", [
    ({}, "ar"), ({"language": "ar", "harakat": False}, "ar"), ({"language": "en"}, "en"),
    ({"harakat": True}, "ar"),  # not installed in this app: the dictation goes on without them
    ({"commands": True, "colour": ["red"]}, "ar"),  # fields that this server does not know
])
async def test_wishes_of_the_page(client, wishes, language):
    engine = FakeEngine(lambda _: None, Transcript(["تم"]))
    use(client, engine)
    assert (await dictate(client, [VOICE], **wishes)).words
    assert engine.asked == [language]


async def test_a_language_that_is_not_installed_is_refused(client):
    use(client, FakeEngine(lambda _: None))
    socket = await listen(client, language="ur")
    assert (await socket.receive_json(timeout=5))["code"] == "bad_request"


async def test_abilities(client, marking_client):
    assert await (await client.get("/api/abilities")).json() == {"languages": ["ar", "en", "ur"], "hands": ["ar", "en", "ur"], "harakat": False, "fixes": True,
                                                                     "notice": False}
    assert (await (await marking_client.get("/api/abilities")).json())["harakat"] is True


# --- Letters that a handwriting does not have

@pytest.mark.parametrize("word, writable", [
    ("كلمة", True), ("كَلِمَةٌ،", True), ("٢٠٢٦", True), ("19,500", True), ("(أ)", True), ("ﻻ", True), ("کتاب", True),
    ("hello", False), ("café", False), ("بـhello", False), ("ٹھیک", False), ("ہے۔", False), ("میں", False),
    ("گھر", False), ("چار", False), ("کی", False), ("हिंदी", False),
])
def test_is_writable(word, writable):
    assert is_writable(word) == writable


async def test_words_with_other_letters_have_no_ink(client):
    choice = await add_handwriting(client)
    use(client, FakeEngine(lambda _: None, Transcript(["hello", "نص", "ہے", "42"])))
    page = await dictate(client, [VOICE], choice)
    assert [bool(word["ink"]) for word in page.words] == [False, True, False, True]


async def test_other_languages_are_not_mixed_with_ink(client):
    choice = await add_handwriting(client)
    use(client, FakeEngine(lambda _: None, Transcript(["نص", "42"])))
    page = await dictate(client, [VOICE], choice, language="en")
    assert [word["ink"] for word in page.words] == [None, None]


# --- Harakat

async def test_harakat_follow_the_settled_words(marking_client, vowels):
    choice = await add_handwriting(marking_client)
    use(marking_client, answers(Transcript(["قال", "نعم."], ["ثم"]), Transcript(["قال", "نعم.", "ثم", "ذهب"])))
    socket = await marking_client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": choice, "harakat": True})
    await socket.send_bytes(VOICE)
    await asyncio.sleep(0.1)
    await socket.send_json({"type": "stop"})
    marked, texts = await harakat_messages(socket)
    assert [(m["from"], [(word["id"], word["text"]) for word in m["words"]]) for m in marked] == [
        (0, [(0, "قال" + FATHA), (1, "نعم." + FATHA)]), (2, [(2, "ثم" + FATHA), (3, "ذهب" + FATHA)])]
    assert all(FATHA not in word["text"] for m in texts for word in m["words"])
    assert vowels.asked == [["قال", "نعم.", "ثم"], ["ثم", "ذهب"]]
    picture = await marking_client.get(marked[0]["words"][0]["ink"]["src"])
    assert picture.content_type == "image/png"


async def test_a_phrase_is_read_with_the_start_of_its_sentence(marking_client, vowels):
    use(marking_client, answers(Transcript(["أولا.", "قال", "أحمد،"], ["ثم"]),
                                Transcript(["أولا.", "قال", "أحمد،", "ثم"])))
    socket = await listen(marking_client, harakat=True)
    await socket.send_bytes(VOICE)
    await asyncio.sleep(0.1)
    await socket.send_json({"type": "stop"})
    marked, _ = await harakat_messages(socket)
    assert vowels.asked == [["أولا.", "قال", "أحمد،", "ثم"], ["قال", "أحمد،", "ثم"]]
    assert [(m["from"], len(m["words"])) for m in marked] == [(0, 3), (3, 1)]


async def test_a_later_phrase_may_change_its_own_sentence_only(marking_client, vowels):
    vowels.add = lambda words: [word + FATHA * len(words) for word in words]  # depends on what is read together
    use(marking_client, answers(Transcript(["أولا.", "قال", "أحمد،"], ["نعم"]),
                                Transcript(["أولا.", "قال", "أحمد،", "نعم", "طبعا."], ["ثم"]),
                                Transcript(["أولا.", "قال", "أحمد،", "نعم", "طبعا.", "ثم"])))
    socket = await listen(marking_client, harakat=True)
    for _ in range(2):
        await socket.send_bytes(VOICE)
        await asyncio.sleep(0.1)
    await socket.send_json({"type": "stop"})
    marked, _ = await harakat_messages(socket)
    # The first phrase is read at once, with the end of the sentence before it.
    assert [(m["from"], [word["text"].count(FATHA) for word in m["words"]]) for m in marked] == [
        (0, [4, 4, 4]), (1, [5, 5, 5, 5]), (5, [1])]


async def test_a_sentence_without_end_is_read_in_parts(marking_client, vowels, monkeypatch):
    monkeypatch.setattr(dictation, "LONG_SENTENCE", 4)
    words = ["أ،"] * 6
    use(marking_client, answers(*[Transcript(words[:count]) for count in range(1, 7)]))
    socket = await listen(marking_client, harakat=True)
    for _ in range(6):
        await socket.send_bytes(VOICE)
        await asyncio.sleep(0.1)
    assert [len(asked) for asked in vowels.asked] == [1, 2, 3, 4, 1, 2]
    await socket.close()


async def harakat_for(client, *transcripts):
    """The words of each harakat message, before the recording ends."""
    use(client, answers(*transcripts))
    socket = await listen(client, harakat=True)
    received = []
    for _ in transcripts:
        await socket.send_bytes(VOICE)
        await asyncio.sleep(0.1)
    await socket.send_json({"type": "ping"})  # not known: the server answers with an error at once
    while (message := await socket.receive_json(timeout=5))["type"] != "error":
        if message["type"] == "harakat":
            received.append([(word["id"], word["text"]) for word in message["words"]])
    return received


async def test_harakat_wait_for_two_more_words(marking_client):
    messages = await harakat_for(marking_client, Transcript(["قال"], ["أحمد"]), Transcript(["قال"], ["أحمد", "نعم"]),
                                 Transcript(["قال", "أحمد", "نعم"], ["ثم"]))
    assert messages == [[(0, "قال" + FATHA)], [(1, "أحمد" + FATHA)]]


async def test_harakat_rest_while_words_arrive(marking_client, vowels):
    vowels.seconds = 0.05
    messages = await harakat_for(marking_client, Transcript(["قال"], ["أحمد", "نعم"]),
                                 Transcript(["قال", "أحمد"], ["نعم", "ثم"]),
                                 Transcript(["قال", "أحمد", "نعم"], ["ثم", "ذهب"]),
                                 Transcript(["قال", "أحمد", "نعم", "ثم", "ذهب"]))
    assert [[id for id, _ in words] for words in messages] == [[0], [1, 2, 3, 4]]


async def test_harakat_of_the_last_words_come_in_a_pause(marking_client):
    messages = await harakat_for(marking_client, Transcript(["قال"], ["أحمد"]), Transcript(["قال", "أحمد"]))
    assert messages == [[(0, "قال" + FATHA), (1, "أحمد" + FATHA)]]


async def test_shown_harakat_change_only_when_a_phrase_ends(marking_client, vowels):
    vowels.add = lambda words: [word + FATHA * len(words) for word in words]  # depends on what is read together
    messages = await harakat_for(
        marking_client, Transcript(["قال"], ["أحمد", "نعم"]), Transcript(["قال", "أحمد"], ["نعم", "ثم"]),
        Transcript(["قال", "أحمد", "نعم،"], ["ثم", "ذهب"]))
    assert [[(id, text.count(FATHA)) for id, text in words] for words in messages] == [
        [(0, 3)], [(1, 4)], [(0, 5), (1, 5), (2, 5)]]


async def test_words_do_not_wait_for_slow_harakat(marking_client, vowels):
    vowels.seconds = 0.5
    use(marking_client, answers(Transcript(["قال", "نعم."]), Transcript(["قال", "نعم."], ["ثم"])))
    socket = await listen(marking_client, harakat=True)
    page = Page(socket)
    await socket.send_bytes(VOICE)
    await page.read()
    await asyncio.sleep(0.05)
    assert vowels.asked
    started = time.perf_counter()
    await socket.send_bytes(VOICE)
    await page.read()
    assert time.perf_counter() - started < 0.2
    await socket.send_json({"type": "stop"})
    assert (await page.read())["final"]
    assert time.perf_counter() - started < 0.4, "the final text waited"
    await socket.close()


async def test_a_new_dictation_need_not_wait_for_harakat(marking_client, vowels):
    vowels.seconds = 0.5
    use(marking_client, answers(Transcript(["نعم."])))
    socket = await listen(marking_client, harakat=True)
    await socket.send_json({"type": "stop"})
    await Page(socket).read_until_final()
    assert marking_client.app[TURNS].dictations
    assert (await dictate(marking_client, [VOICE])).words


async def test_failed_harakat_leave_the_text(marking_client, vowels):
    vowels.add = lambda words: words[1:]  # one too few
    use(marking_client, answers(Transcript(["قال", "نعم."])))
    socket = await listen(marking_client, harakat=True)
    await socket.send_json({"type": "stop"})
    marked, texts = await harakat_messages(socket)
    assert marked == [] and texts[-1]["final"]


async def test_no_harakat_unless_asked(marking_client, vowels):
    await dictate(marking_client, [VOICE] * 50)
    await dictate(marking_client, [VOICE] * 50, language="en", harakat=True)
    assert vowels.asked == []


async def test_harakat_for_the_text_on_the_page(marking_client, vowels):
    long = "ا" * 61
    response = await marking_client.post("/api/harakat", json={"words": ["قال", long, "نعم."]})
    assert await response.json() == {"words": ["قال" + FATHA, long, "نعم." + FATHA]}
    assert vowels.asked == [["قال", "نعم."]]
    assert await (await marking_client.post("/api/harakat", json={"words": []})).json() == {"words": []}


@pytest.mark.parametrize("words", [None, "نص", [5], [""], ["كلمة أخرى"], ["نص"] * 201])
async def test_bad_harakat_requests(marking_client, words):
    response = await marking_client.post("/api/harakat", json={"words": words})
    assert (response.status, (await response.json())["code"]) == (400, "bad_request")


async def test_harakat_problems_are_explained(client, marking_client, vowels):
    response = await client.post("/api/harakat", json={"words": ["نص"]})
    assert (response.status, (await response.json())["code"]) == (400, "bad_request")
    vowels.add = None
    response = await marking_client.post("/api/harakat", json={"words": ["نص"]})
    assert (response.status, (await response.json())["code"]) == (500, "harakat_failed")
    assert marking_client.app[HARAKAT].installed()


# --- Other languages than the chosen one

def mixed(settled, newest="", language="ar"):
    """A transcript in which words with Latin letters are English."""
    words = settled.split() + newest.split()
    return Transcript(settled.split(), newest.split(), [(i / 2, i / 2 + 0.4) for i in range(len(settled.split()))],
                      ["en" if word.isascii() else "ar" for word in words], language)


async def test_only_who_asks_gets_other_languages(client):
    engine = FakeEngine(lambda _: None, Transcript(["نعم"]))
    use(client, engine)
    page = await dictate(client, [VOICE], notice=True)
    assert engine.asked == ["ar"] and list(engine.others) == ["en"]
    await dictate(client, [VOICE])  # a page from before
    assert not engine.others
    assert "language" not in page.words[0], "the engine did not say"


async def test_a_wish_to_notice_must_be_yes_or_no(client):
    socket = await listen(client, notice="yes")
    assert (await socket.receive_json(timeout=5))["code"] == "bad_request"


async def test_the_page_learns_the_language_of_each_word(client):
    """The first guess of a phrase is in the wrong language, and is replaced."""
    use(client, answers(mixed("قال لي", "قود مورنن"), mixed("قال لي", "good morning", "en"),
                        mixed("قال لي", "good morning", "ar"), mixed("قال لي good morning", "", "ar")))
    socket = await listen(client, notice=True)
    page, told = Page(socket), []
    for _ in range(3):
        await socket.send_bytes(VOICE)
        told.append((await page.read())["language"])
    assert told == ["ar", "en", "ar"], "also when only the language in use has changed"
    await socket.send_json({"type": "stop"})
    await page.read_until_closed()
    assert [(word["text"], word["language"]) for word in page.words] == [
        ("قال", "ar"), ("لي", "ar"), ("good", "en"), ("morning", "en")]


async def test_only_arabic_words_get_ink(client):
    """Also in a recording that began in another language, and also for words that the handwriting could write."""
    choice = await add_handwriting(client)
    words = Transcript(["42", "نص", "42"], [], [], ["en", "ar", "ar"], "ar")
    use(client, FakeEngine(lambda _: None, words))
    page = await dictate(client, [VOICE], choice, language="en", notice=True)
    assert [bool(word["ink"]) for word in page.words] == [False, True, True]


async def test_only_arabic_words_get_harakat(marking_client, vowels):
    use(marking_client, answers(mixed("قال أحمد", "good", "en"), mixed("قال أحمد good morning.", "ثم", "ar"),
                                mixed("قال أحمد good morning. ثم ذهب")))
    socket = await listen(marking_client, harakat=True, notice=True, language="en")
    for _ in range(2):
        await socket.send_bytes(VOICE)
        await asyncio.sleep(0.1)
    await socket.send_json({"type": "stop"})
    marked, _ = await harakat_messages(socket)
    assert [(word["id"], word["text"]) for m in marked for word in m["words"]] == [
        (0, "قال" + FATHA), (1, "أحمد" + FATHA), (4, "ثم" + FATHA), (5, "ذهب" + FATHA)]
    assert all(not word.isascii() for asked in vowels.asked for word in asked)
