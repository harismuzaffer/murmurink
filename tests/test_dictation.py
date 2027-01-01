"""The /ws/dictate protocol."""
import asyncio
import time

import numpy as np
import pytest

from helpers import add_handwriting, place
from murmurink.handwriting import stand_in as handwriting
from murmurink.server import dictation
from murmurink.server.app import ENGINE, TURNS
from murmurink.speech import Transcript
from murmurink.speech.stand_in import SCRIPT, SECONDS_PER_WORD

VOICE = (np.sin(np.arange(320) / 5) * 8000).astype("<i2").tobytes()  # 20 ms
SILENCE = bytes(640)


class Page:
    """Keeps the words the way the web page does."""

    def __init__(self, socket):
        self.socket = socket
        self.words = []
        self.history = []

    async def read(self):
        message = await self.socket.receive_json(timeout=5)
        assert message["type"] == "text", message
        self.words[message["settled_from"]:] = message["words"]
        self.history.append([dict(word) for word in self.words])
        return message

    async def read_until_final(self):
        while not (await self.read())["final"]:
            pass

    async def read_until_closed(self):
        await self.read_until_final()
        while not (message := await self.socket.receive(timeout=5)).type.name.startswith("CLOS"):
            assert message.json()["final"]
            self.words[message.json()["settled_from"]:] = message.json()["words"]


async def dictate(client, chunks, choice=None, **wishes):
    """Send chunks and return the page after the final text."""
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": choice, **wishes})
    for chunk in chunks:
        await socket.send_bytes(chunk)
        await asyncio.sleep(0.001)
    await socket.send_json({"type": "stop"})
    page = Page(socket)
    await page.read_until_closed()
    return page


async def test_words_arrive_while_speaking(client):
    """No stop message is ever sent here, and words come anyway."""
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    for _ in range(20):
        await socket.send_bytes(VOICE)
    message = await socket.receive_json(timeout=2)
    assert message == {"type": "text", "settled_from": 0, "final": False,
                       "words": [{"id": 0, "text": SCRIPT[0][0], "settled": False, "ink": None}]}
    await socket.close()


async def test_full_text_and_settled_words_never_change(client):
    page = await dictate(client, [VOICE] * 200)
    count = int(200 * 0.02 / SECONDS_PER_WORD)
    assert [word["text"] for word in page.words] == [SCRIPT[i][1] for i in range(count)]
    assert all(word["settled"] for word in page.words)
    for before, after in zip(page.history, page.history[1:]):
        settled = [word for word in before if word["settled"]]
        assert after[:len(settled)] == settled
    texts = {word["text"] for words in page.history for word in words}
    assert SCRIPT[1][0] in texts, "the script's first guess was never shown"


async def test_silence_gives_no_words(client):
    assert (await dictate(client, [SILENCE] * 50)).words == []


async def test_ink_is_sent_and_can_be_fetched(client):
    choice = await add_handwriting(client)
    page = await dictate(client, [VOICE] * 100, choice)
    assert page.words
    for word in page.words:
        assert {"src", "width", "height", "baseline", "advance", "line_height"} == word["ink"].keys()
        response = await client.get(word["ink"]["src"])
        assert response.content_type == "image/png"
        assert "immutable" in response.headers["Cache-Control"]


async def test_text_does_not_wait_for_slow_ink(client, monkeypatch):
    choice = await add_handwriting(client)
    quick = handwriting.FontProfile.draw_word

    def slow(self, word, seed):
        time.sleep(0.4)
        return quick(self, word, seed)

    monkeypatch.setattr(handwriting.FontProfile, "draw_word", slow)
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": choice})
    started = time.perf_counter()
    await socket.send_bytes(VOICE * 20)
    page = Page(socket)
    await page.read()
    assert time.perf_counter() - started < 0.3
    assert page.words[0]["ink"] is None
    await page.read()
    assert page.words[0]["ink"], "the ink should follow"
    await socket.close()


async def test_failed_ink_leaves_the_text(client, monkeypatch):
    choice = await add_handwriting(client)

    def explode(*_):
        raise RuntimeError("bug")

    monkeypatch.setattr(handwriting.FontProfile, "draw_word", explode)
    page = await dictate(client, [VOICE] * 50, choice)
    assert page.words and all(word["ink"] is None for word in page.words)


async def test_unknown_handwriting_leaves_the_text(client):
    page = await dictate(client, [VOICE] * 50, "../../etc")
    assert page.words and all(word["ink"] is None for word in page.words)


@pytest.mark.parametrize("first", ["not json", "[]", "{}", '{"type":"stop"}', '{"type":"start","handwriting":5}',
                                   '{"type":"start","language":5}', '{"type":"start","language":["ar"]}',
                                   '{"type":"start","harakat":1}'])
async def test_bad_start(client, first):
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_str(first)
    assert (await socket.receive_json(timeout=5))["code"] == "bad_request"
    assert (await socket.receive(timeout=5)).type.name.startswith("CLOS")


async def test_bad_audio_and_messages(client):
    for bad in [b"123", "nonsense", '{"type":"dance"}']:
        socket = await client.ws_connect("/ws/dictate")
        await socket.send_json({"type": "start", "handwriting": None})
        await (socket.send_bytes(bad) if isinstance(bad, bytes) else socket.send_str(bad))
        assert (await socket.receive_json(timeout=5))["code"] == "bad_request"
        await socket.close()


async def test_oversized_message_closes_the_connection(client):
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    await socket.send_bytes(bytes(200_000))
    assert (await socket.receive(timeout=5)).type.name.startswith("CLOS")


async def test_second_tab_is_told_to_wait_until_the_first_leaves(client):
    first = await client.ws_connect("/ws/dictate")
    await first.send_json({"type": "start", "handwriting": None})
    second = await client.ws_connect("/ws/dictate")
    assert (await second.receive_json(timeout=5))["code"] == "busy"
    await first.close()
    while client.app[TURNS].dictations:
        await asyncio.sleep(0.01)
    assert (await dictate(client, [VOICE] * 50)).words


class FakeEngine:
    """An engine whose session does what a test needs."""

    def __init__(self, feed, final=Transcript()):
        self.feed = feed
        self.finish = lambda: final
        self.asked = []  # the language of each recording

    def languages(self):
        return ["ar", "en"]

    def notices(self):
        return True

    def open(self, language="ar", expected=(), others=None):
        self.asked.append(language)
        self.expected, self.others = expected, others
        return self


def use(client, engine):
    client.app._state[ENGINE] = engine  # the app is frozen once it runs


async def test_engine_crash_is_reported(client):
    def explode(_):
        raise RuntimeError("bug")

    use(client, FakeEngine(explode))
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    await socket.send_bytes(VOICE)
    assert (await socket.receive_json(timeout=5))["code"] == "speech_failed"


async def test_slow_engine_gets_all_audio_in_larger_pieces(client):
    sizes = []

    def feed(pcm):
        assert pcm.dtype == np.float32 and np.abs(pcm).max() <= 1
        sizes.append(len(pcm))
        time.sleep(0.05)

    use(client, FakeEngine(feed, Transcript(["تم"])))
    page = await dictate(client, [VOICE] * 100)
    assert sum(sizes) == 100 * 320
    assert len(sizes) < 50
    assert [word["text"] for word in page.words] == ["تم"]


async def test_settled_words_are_protected_from_the_engine(client):
    use(client, FakeEngine(lambda _: Transcript(["أول"], ["ثان"]), Transcript(["غير", "ثالث"])))
    page = await dictate(client, [VOICE] * 5)
    assert [word["text"] for word in page.words] == ["أول", "ثالث"]


async def test_page_can_lose_its_newest_words(client):
    answers = iter([Transcript(["أ"], ["ب", "ج"]), Transcript(["أ"], [])])
    use(client, FakeEngine(lambda _: next(answers, None), Transcript(["أ"])))
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    page = Page(socket)
    await socket.send_bytes(VOICE)
    await page.read()
    assert len(page.words) == 3
    await socket.send_bytes(VOICE)
    message = await page.read()
    assert message["settled_from"] == 1 and message["words"] == []
    await socket.close()


async def test_far_behind_nothing_is_dropped(client, monkeypatch):
    """The page is asked to stop, and what was said until then still reaches the engine."""
    monkeypatch.setattr(dictation, "SLOW_BACKLOG", 20 * len(VOICE))
    heard = []

    def feed(pcm):
        time.sleep(0.1)
        heard.append(len(pcm))

    use(client, FakeEngine(feed, Transcript(["تم"])))
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    for _ in range(200):
        await socket.send_bytes(VOICE)
    request = await socket.receive_json(timeout=5)
    assert (request["type"], request["code"]) == ("please_stop", "too_slow")
    await socket.send_json({"type": "stop"})
    page = Page(socket)
    await page.read_until_final()
    assert sum(heard) == 200 * 320
    assert [word["text"] for word in page.words] == ["تم"]


async def test_page_hears_that_the_last_words_are_coming(client, monkeypatch):
    monkeypatch.setattr(dictation, "SIGN_OF_LIFE", 0.05)
    engine = FakeEngine(lambda _: None)
    engine.finish = lambda: time.sleep(0.3) or Transcript(["تم"])
    use(client, engine)
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    await socket.send_json({"type": "stop"})
    assert await socket.receive_json(timeout=5) == {"type": "working"}


async def test_leaving_after_stop_makes_room_at_once(client):
    engine = FakeEngine(lambda _: None)
    engine.finish = lambda: time.sleep(1.5) or Transcript()
    use(client, engine)
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    await socket.send_json({"type": "stop"})
    await asyncio.sleep(0.2)
    started = time.perf_counter()
    await socket.close()  # returns once the server has noticed
    while client.app[TURNS].dictations:
        await asyncio.sleep(0.01)
    assert time.perf_counter() - started < 0.5


async def test_new_dictation_need_not_wait_for_late_ink(client, monkeypatch):
    choice = await add_handwriting(client)
    quick = handwriting.FontProfile.draw_word
    monkeypatch.setattr(handwriting.FontProfile, "draw_word",
                        lambda *given: time.sleep(0.3) or quick(*given))
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": choice})
    await socket.send_bytes(VOICE * 90)
    await socket.send_json({"type": "stop"})
    await Page(socket).read_until_final()
    assert client.app[TURNS].dictations, "all ink is drawn already, so this tests nothing"
    page = await dictate(client, [VOICE] * 50)
    assert page.words


async def test_audio_reaches_the_engine_in_order(client):
    heard = []

    def feed(pcm):
        time.sleep(0.01)  # so that several chunks wait and are joined
        heard.append(pcm)

    use(client, FakeEngine(feed))
    chunks = [np.full(320, number, "<i2").tobytes() for number in range(1, 101)]
    await dictate(client, chunks)
    assert (np.concatenate(heard) * 32768).tolist() == [n for n in range(1, 101) for _ in range(320)]


async def test_stopping_the_server_ends_a_dictation(client):
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    await asyncio.sleep(0.05)
    stopping = asyncio.create_task(client.app.shutdown())
    message = await socket.receive(timeout=2)
    assert message.type.name.startswith("CLOS") and socket.close_code == 1001  # going away
    await stopping


async def test_a_handwriting_is_read_only_once(client, monkeypatch):
    """The dictation and its first words all ask for it at the same time."""
    one = await add_handwriting(client)
    inker = place(client).inker
    inker.forget(one)
    loads = []
    load = handwriting.load
    monkeypatch.setattr(handwriting, "load", lambda folder: loads.append(folder) or time.sleep(0.05) or load(folder))
    # Both reads are queued before the first one can report back.
    first, second = [inker.thread.submit(inker.read, one) for _ in range(2)]
    assert await asyncio.wrap_future(first) is await asyncio.wrap_future(second)
    assert len(loads) == 1


async def test_stuck_engine_is_given_up(client, monkeypatch):
    monkeypatch.setattr(dictation, "ENGINE_PATIENCE", 0.2)
    monkeypatch.setattr(dictation, "SIGN_OF_LIFE", 0.05)
    engine = FakeEngine(lambda _: Transcript(["تم"]))
    engine.finish = lambda: time.sleep(1.5) or Transcript()
    use(client, engine)
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    await socket.send_bytes(VOICE)
    await Page(socket).read()
    await socket.send_json({"type": "stop"})
    while (message := await socket.receive_json(timeout=1))["type"] == "working":
        pass
    assert message["code"] == "speech_stuck"
    use(client, FakeEngine(lambda _: None, Transcript(["تم"])))
    assert (await dictate(client, [VOICE])).words  # the stuck call is still running


async def test_long_audio_gets_more_time(client, monkeypatch):
    """A slow engine that works through a long backlog is not stuck."""
    monkeypatch.setattr(dictation, "ENGINE_PATIENCE", 0.1)
    use(client, FakeEngine(lambda _: time.sleep(0.5), Transcript(["تم"])))
    page = await dictate(client, [VOICE * 50])  # one second of sound: 4 seconds more
    assert [word["text"] for word in page.words] == ["تم"]


async def test_page_that_ignores_the_request_to_stop_cannot_fill_the_memory(client, monkeypatch):
    monkeypatch.setattr(dictation, "SLOW_BACKLOG", 10 * len(VOICE))
    monkeypatch.setattr(dictation, "MAX_BACKLOG", 20 * len(VOICE))
    heard = []

    def feed(pcm):
        time.sleep(0.3)
        heard.append(len(pcm))

    use(client, FakeEngine(feed, Transcript(["تم"])))
    socket = await client.ws_connect("/ws/dictate")
    await socket.send_json({"type": "start", "handwriting": None})
    await socket.send_bytes(VOICE)
    await asyncio.sleep(0.1)  # the engine is busy with this one while the rest arrives
    for _ in range(100):
        await socket.send_bytes(VOICE)
    assert (await socket.receive_json(timeout=5))["type"] == "please_stop"
    page = Page(socket)
    await page.read_until_final()  # although no stop message was sent
    assert sum(heard) == (1 + 21) * 320
    assert page.words
