"""Corrections exist twice, in Python (murmurink/fixes) and in JavaScript (web/engine/fixes). Both must find the same."""
import asyncio
import gzip
import json
import random
import sys
from pathlib import Path

import pytest

from murmurink.fixes import Heard, phrases, slips
from murmurink.fixes.expected import expected
from murmurink.server.dictation import Dictation
from murmurink.server.fixer import Fixer
from murmurink.server.own_words import MAX_OWN_WORDS, clean
from murmurink.server.problems import Problem
from murmurink.speech import Transcript
from test_ink import node

sys.path.insert(0, str(Path(__file__).parents[2] / "browser"))
import build_page_data  # noqa: E402  (found by the line above)

# Left out on purpose: two own words with the same misheard spelling. Which of them a word that sounds nearly like it becomes
# is left to numpy's sorting on the server, which does not keep the order of equals. Both sides then only suggest it.
OWN = {
    "en": [("Muzaffar", ["muzaffer", "moose affair"]), ("Ambreen", ["embree in"]), ("Zyx", []), ("there", ["their"]),
           ("Noman", ["no man"]), ("Muzaffar", ["muzaffer", "moose affair"]), ("Ünal Çelik", ["oon all", "İnal"]), ("...", [])],
    "ar": [("خطّ", ["خط"]), ("مظفر", ["مزفر"]), ("Murmurink", ["خت"])],
    "ur": [("عنبرین", ["امبرین"]), ("خط", [])],
}
MARKS = [",", ".", "?", "!", "…", "،", "؟", "’s", "'s", "\"", "?!"]
ODD = ["٣٤", "A", "I", "12.5", "…", "-", "", "ß", "😀", "²", "a_b", "İzmir", "'", "ﷺ"]


class Speaker:
    """Makes up sentences with phrases, damaged phrases, repeats, cut words, corrections and odd signs."""

    def __init__(self, seed: int):
        self.chance = random.Random(seed)
        self.words = {language: sorted(words) for language, words in phrases.read_common_words().items()}
        self.phrases = {language: [spelling for one in some for spelling in (one.text, *one.fine, *one.also, *one.heard, *one.maybe)]
                        for language, some in phrases.read_phrases().items()}

    def sentence(self, language: str) -> list[str]:
        words = self.chance.choices(self.words[language], k=self.chance.randint(0, 14))
        for _ in range(self.chance.randint(0, 4)):
            place = self.chance.randint(0, len(words))
            words[place:place] = self.chance.choice([self.phrase, self.repeat, self.restart, self.cut, self.correction, self.odd])(language, words[:place])
        return words

    def phrase(self, language, _):
        own = [spelling for text, heard in OWN[language] for spelling in (text, *heard)]
        letters = list(self.chance.choice(self.phrases[language] + 3 * own))
        for _ in range(self.chance.choice([0, 0, 1, 2])):
            place = self.chance.randrange(len(letters))
            letter = letters[place]
            other = self.chance.choice("aeiouhrlmn" if language == "en" else "اوينمره")
            letters[place:place + 1] = self.chance.choice([[], [letter, letter], [other], [" ", letter]])
        return "".join(letters).split()

    def repeat(self, language, before):
        rules = slips.RULES[language]
        if self.chance.random() < 0.5:
            some = self.chance.choices(sorted(rules.unfinished | rules.doubtful | rules.linking | rules.pronouns), k=self.chance.randint(1, 3))
            return (some + [some[-1] + self.chance.choice(["", ","])])[:len(some)] + some
        return before[-self.chance.randint(1, 6):]

    def restart(self, language, _):
        """A start that is said two or three times, or that goes on differently."""
        rules = slips.RULES[language]
        some = sorted(rules.unfinished | rules.leading | rules.dangling | rules.stranded | rules.numbers) + self.words[language][:200]
        start = self.chance.choices(some, k=self.chance.randint(2, 5))
        mark = self.chance.choice(["", "", ",", ".", "...", "…", "?"])
        first = [self.chance.choice([start[0], start[0].capitalize()]), *start[1:-1], start[-1] + mark]
        again = start[:self.chance.choice([5, 5, 5, -1, -2])]
        return first * self.chance.choice([1, 1, 2]) + again + self.chance.choice([[], [start[-1] + "ed"], ["x"]])

    def cut(self, language, _):
        whole = self.chance.choice(self.words[language])
        return [whole[:self.chance.randint(1, len(whole))], whole]

    def correction(self, language, _):
        rules = slips.RULES[language]
        kind = sorted(self.chance.choice(rules.kinds)) + ["5", "7"]
        opener, closer = (self.chance.choice(sorted(some) + [""]) for some in (rules.openers, rules.closers))
        mark = self.chance.choice(["", ",", "،", "?"])
        marker = self.chance.choice(sorted(rules.markers))
        old, new = self.chance.choices(kind, k=2)
        return f"{opener} {old} {closer}{mark} {marker}{mark} {opener} {new} {closer}".split()

    def odd(self, _, before):
        word = before[-1] if before else "x"
        return [self.chance.choice([word + self.chance.choice(MARKS), word.upper(), word.capitalize(), f"“{word}”", *self.chance.choices(ODD, k=3)])]

    def timed(self, words: list[str]) -> list[list]:
        now, heard = self.chance.choice([0, 0, 7]), []
        for word in words:
            start = now + self.chance.choice([0, 0.05, 0.3, 0.6])
            now = start + 0.3
            heard.append([word, round(start, 2), round(now, 2)])
        return heard


def own_words(language: str) -> list[dict]:
    return [{"text": text, "heard": heard} for text, heard in OWN[language]]


def as_json(fixes: list) -> list[dict]:
    return [{"start": fix.start, "stop": fix.stop, "text": fix.text, "isSure": fix.is_sure, "reason": fix.reason} for fix in fixes]


def test_the_same_fixes():
    speaker = Speaker(1)
    jobs = []
    for number in range(5000):
        language = ("en", "en", "ar", "ur")[number % 4]
        jobs.append({"words": speaker.timed(speaker.sentence(language)), "language": language, "own": own_words(language) if number % 8 < 4 else []})
    found = {"phrase": 0, "own_word": 0, "slip": 0}
    for job, got in zip(jobs, node("corrections.mjs", "find", given=jobs), strict=True):
        words = [Heard(*word) for word in job["words"]]
        own = [phrases.OwnWord(word["text"], word["heard"]) for word in job["own"]]
        wanted = [phrases.find(words, job["language"], own), slips.find(words, job["language"])]
        assert got == [as_json(fixes) for fixes in wanted], " ".join(word.text for word in words)
        for fix in wanted[0] + wanted[1]:
            found[fix.reason] += 1
    assert min(found.values()) > 100, found  # otherwise this test shows nothing


def test_an_unknown_language_has_no_fixes():
    assert node("corrections.mjs", "find", given=[{"words": [["the", 0, 1], ["the", 1, 2]], "language": "xx", "own": []}]) == [[[], []]]


def test_the_packed_lists_are_those_of_the_server():
    kept = json.loads(gzip.decompress((build_page_data.TARGET / "fixes.bin").read_bytes()))
    assert kept == build_page_data.fixes_file(), "run: uv run python browser/build_page_data.py"


def test_the_same_expected_phrases():
    jobs = [[language, own] for language in ("en", "ar", "ur", "xx") for own in ([], ["Muzaffar", "خطاط", "Ünal Çelik Xyzzy", "Murmurink"])]
    assert node("corrections.mjs", "expected", given=jobs) == [expected(language, own) for language, own in jobs]


@pytest.mark.parametrize("words", [
    [], [{"text": " a  b\n"}], [{"text": "a\u200b\u0007", "heard": [" x\ty "]}], [{"text": ""}], [{"text": "a" * 60}], [{"text": "a" * 61}],
    [{"text": "😀" * 60}], [{"text": 5}], [{"heard": []}], ["a"], "a", None, [{"text": "a", "heard": "b"}], [{"text": "a", "heard": ["b"] * 11}],
    [{"text": "a", "heard": [""]}], [{"text": "a", "heard": [None]}], [{"text": "a"}] * MAX_OWN_WORDS, [{"text": "a"}] * (MAX_OWN_WORDS + 1), [[]],
])
def test_own_words_are_checked_as_on_the_server(words):
    try:
        wanted = clean({"words": words})
    except Problem as problem:
        wanted = problem.code
    assert node("corrections.mjs", "clean", given=[words]) == [wanted]


# --- When fixes and harakat are sent

class Socket:
    """Keeps what the server would send."""

    def __init__(self):
        self.sent = []

    async def send_json(self, message):
        self.sent.append(message)


class CountingHarakat:
    """Marks a word with the number of words after it, so that every new reading shows."""

    def installed(self):
        return True

    async def add(self, words):
        return [f"{word}{len(words) - index}" for index, word in enumerate(words)]


class NoFiles:
    """Own words without a disk."""

    def __init__(self, words):
        self.words = words


def recordings(count: int) -> list[dict]:
    """Recordings whose settled words grow, with some words after them that may still change. In every third one the
    speaker goes over to other languages, and Murmurink notices it."""
    speaker, made = Speaker(2), []
    for number in range(count):
        language, is_mixed = ("ar", "ar", "en", "ur")[number % 4], number % 3 == 0
        spoken, words = [], []
        for _ in range(6):
            now = speaker.chance.choice(["ar", "en", "ur"]) if is_mixed else language
            part = speaker.sentence(now) + [speaker.chance.choice(["نعم.", "ثم،", "و"])]
            words += part
            spoken += [now] * len(part)
        heard = speaker.timed(words)
        states, settled = [], 0
        while settled < len(heard):
            settled = min(len(heard), settled + speaker.chance.choice([0, 1, 1, 2, 5, 30]))
            newest = heard[settled:settled + speaker.chance.choice([0, 1, 2, 3])]
            told = {"languages": spoken[:settled + len(newest)]} if is_mixed else {}
            states.append({"settled": [word[0] for word in heard[:settled]], "newest": [word[0] for word in newest],
                           "times": [word[1:] for word in heard[:settled]], "isBehind": speaker.chance.random() < 0.2} | told)
        made.append({"language": language, "own": own_words(language), "states": states})
    return made


class States:
    """Takes the place of the event for which `Dictation.improve` waits: gives it one state after the other."""

    def __init__(self, dictation: Dictation, states: list[dict]):
        self.dictation, self.states, self.answers = dictation, list(states), []

    async def wait(self) -> None:
        dictation, state = self.dictation, self.states.pop(0)
        dictation.socket.sent = []
        self.answers.append(dictation.socket.sent)
        dictation.audio = bytearray(10 ** 6 if state["isBehind"] else 0)
        dictation.transcript = Transcript(state["settled"], state["newest"], [tuple(time) for time in state["times"]],
                                          state.get("languages", []))
        dictation.sent = [dictation.for_page(index, word) for index, word in enumerate(dictation.words())]
        dictation.final_sent = not self.states

    def clear(self) -> None:
        pass


async def by_server(recording: dict, fixer: Fixer, monkeypatch) -> list[list[dict]]:
    """What the server sends after each state."""
    dictation = Dictation(Socket(), None, None, CountingHarakat(), fixer, NoFiles(recording["own"]))
    dictation.language = recording["language"]
    dictation.wants_harakat = True
    dictation.sent_changed = States(dictation, recording["states"])
    monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: 0.0)  # so that harakat never rest
    await dictation.improve()
    return dictation.sent_changed.answers


def without(messages: list[dict], key: str) -> list[dict]:
    """The messages without one detail of their words."""
    return [message | {"words": [{name: value for name, value in word.items() if name != key} for word in message["words"]]}
            for message in messages]


def test_the_same_messages_in_the_same_order(monkeypatch):
    made = recordings(160)
    fixer = Fixer(phrases, slips)
    kinds = set()
    try:
        for recording, got in zip(made, node("corrections.mjs", "improve", given=made), strict=True):
            wanted = asyncio.run(by_server(recording, fixer, monkeypatch))
            for mine, theirs in zip(got, wanted, strict=True):
                assert without(mine, "seed") == without(theirs, "ink")
                kinds |= {message["type"] for message in theirs}
    finally:
        fixer.close()
    assert kinds == {"fix", "harakat"}
