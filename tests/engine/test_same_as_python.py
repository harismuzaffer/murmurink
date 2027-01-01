"""The parts that exist twice, in Python for the server and in JavaScript for the browser, must do the same."""
import asyncio
import json
import random
import subprocess
from pathlib import Path

import pytest

from murmurink.harakat import installed, load
from murmurink.server.dictation import Dictation
from murmurink.speech.settling import Settler, Word

HERE = Path(__file__).parent
BUILT = HERE.parents[1] / "models" / "browser" / "manifest.json"
VOCABULARY = "في البيت كبير. قال، كتب كاتب؟ من إلى هذا «الذي» ذهب… يوم".split()


def node(script: str, *arguments: str, given=None):
    """What a script of this folder prints."""
    result = subprocess.run(["node", str(HERE / script), *arguments], input=json.dumps(given), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def recording(chance: random.Random) -> list:
    """Made-up recogniser output: words come, change, move, split and merge; the first ones become final."""
    updates, words, committed, now = [], [], 0, 0.0
    for _ in range(chance.randint(5, 120)):
        now = round(now + chance.choice([0.02, 0.1, 0.3, 0.9]), 2)
        for _ in range(chance.choice([0, 0, 1, 1, 2])):
            start = words[-1]["end"] if words else 0.0
            words = words + [{"text": chance.choice(VOCABULARY), "start": round(start, 2), "end": round(max(now, start + 0.1), 2)}]
        if len(words) > committed and chance.random() < 0.4:
            place = chance.randrange(committed, len(words))
            changed = dict(words[place], text=chance.choice(VOCABULARY), end=round(words[place]["end"] + chance.choice([-0.1, 0, 0.2]), 2))
            words = words[:place] + chance.choice([[changed], [changed], [], [changed, words[place]]]) + words[place + 1:]
        if chance.random() < 0.1:
            committed = chance.randint(committed, len(words))
        updates.append([now, words, committed])
    return updates


def cases(count: int = 400) -> list:
    chance = random.Random(5)
    return [recording(chance) for _ in range(count)]


def transcripts(updates: list) -> list:
    """The answers of the Python version, the final one last."""
    settler, answers = Settler(), []
    for now, words, committed in updates:
        answers.append(settler.update(now, [Word(**word) for word in words], committed))
    return answers + [settler.finish([Word(**word) for word in updates[-1][1]])]


def as_json(transcript) -> dict:
    return {"settled": transcript.settled, "newest": transcript.newest, "times": [list(time) for time in transcript.times]}


class Socket:
    """Keeps what the server would send."""

    def __init__(self):
        self.sent = []

    async def send_json(self, message):
        self.sent.append(message)


def dictation() -> Dictation:
    return Dictation(Socket(), None, None, None, None, None)


def test_settling_and_text_messages():
    given = cases()
    for updates, got in zip(given, node("replay.mjs", "settling", given=given), strict=True):
        answers = transcripts(updates)
        assert got["answers"] == [as_json(answer) for answer in answers]
        server = dictation()
        for answer in answers:
            server.transcript = answer
            asyncio.run(server.send(server.words(), answer is answers[-1]))
        assert [message for message in got["messages"] if message] == server.socket.sent


def test_settled_words_never_change():
    for played in node("replay.mjs", "settling", given=cases()):
        before = []
        for answer in played["answers"]:
            assert answer["settled"][:len(before)] == before
            before = answer["settled"]


def test_words_wait_for_a_second_reading():
    """In the browser readings are rare, so a word that only the stream or one reading wrote must not settle by time."""
    words = [{"text": text, "start": start, "end": start + 0.4} for start, text in enumerate("one two three four".split())]
    steps = [(5, 0, 0), (7, 3, 1), (9, 3, 1), (9.1, 4, 2), (11, 4, 3), (11.1, 4, 3)]  # time, words that were read, readings
    [answers] = node("replay.mjs", "readings", given=[[[now, words, 0, {"words": read, "count": count}] for now, read, count in steps]])
    assert [len(answer["settled"]) for answer in answers] == [0, 0, 0, 3, 4, 4]
    [answers] = node("replay.mjs", "readings", given=[[[5, words, 2, {"words": 2, "count": 1}]]])
    assert answers[0]["settled"] == ["one", "two"]  # final for the recogniser itself


def test_pace_follows_the_device():
    """Too much work means less reading; silence says nothing; going back up waits until there is room for it."""
    speech = lambda busy, seconds: [[1, busy, 0.1]] * seconds
    fine, slow, silent, quick_again, between = node("replay.mjs", "pacing", given=[
        speech(0.7, 40), speech(0.9, 40), speech(0.9, 8) + [[1, 0.1, 5]] * 60, speech(0.9, 8) + speech(0.4, 8), speech(0.9, 8) + speech(0.6, 40)])
    assert set(fine) == {2}
    assert slow[7:] == [1] * 8 + [0] * 25
    assert silent[-1] == 1 and quick_again[-1] == 2 and between[-1] == 1


class CountingHarakat:
    """Marks a word with the number of words after it, so that every new reading shows."""

    async def add(self, words):
        return [f"{word}{len(words) - index}" for index, word in enumerate(words)]


async def marked_by_server(answers: list, monkeypatch) -> list:
    server, sent = dictation(), []
    server.harakat = CountingHarakat()
    monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: 0.0)  # so that harakat never rest
    for answer in answers:
        server.socket.sent.clear()
        await server.add_harakat(server.written(answer.settled), answer.newest)
        sent.append([{"id": word["id"], "text": word["text"]} for message in server.socket.sent for word in message["words"]])
    return sent


def test_when_words_get_their_harakat(monkeypatch):
    given = [transcripts(updates) for updates in cases()]
    got = node("replay.mjs", "harakat", given=[[as_json(answer) for answer in answers] for answers in given])
    for answers, words in zip(given, got, strict=True):
        assert words == asyncio.run(marked_by_server(answers, monkeypatch))


@pytest.mark.skipif(not (installed() and BUILT.exists()), reason="not built: uv run python browser/build.py")
def test_harakat(tmp_path):
    chance = random.Random(3)
    sentences = [entry["transcript"].split() for line in (HERE.parents[1] / "testdata/speech/manifest.jsonl").read_text().splitlines()
                 if (entry := json.loads(line)).get("transcript")]
    odd = ["كِتاب", "مُحمّد", "ـعـلم", "Murmurink", "٢٠٢٦", "شكرًا", "شكراً", "ّ", "پاکستان", "ٱلله", "😀سلام", "طويل" * 200]
    sentences += [chance.sample(odd + VOCABULARY, 8) for _ in range(60)] + [[], [""], chance.choices(VOCABULARY[:2], k=300)]
    given = tmp_path / "sentences.json"
    given.write_text(json.dumps(sentences))
    vowels = load()
    assert node("harakat.mjs", str(given)) == [vowels.add(sentence) for sentence in sentences]


@pytest.mark.skipif(not BUILT.exists(), reason="not built: uv run python browser/build.py")
def test_expected_phrases_are_preferred():
    """As in tests/speech/test_tinyasr.py: a phrase that is nearly the same wins, others change nothing."""
    entries = [json.loads(line) for line in (HERE.parents[1] / "testdata/speech/languages.jsonl").read_text().splitlines()]
    path = next(entry["file"] for entry in entries if entry["id"] == "en_fleurs_3")
    lists = [[], ["interpersonal communications"], ["Assalamu alaikum", "Hyderabad"] * 500]
    plain, near, other = node("expected.mjs", "en", str(HERE.parents[1] / "testdata" / path), given=lists)
    assert "interpersonal communication." in plain and "interpersonal communications" in near
    assert "interpersonal communication." in other
