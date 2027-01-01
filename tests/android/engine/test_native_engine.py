"""The native engine of the Android app, run as a program on this computer with the page's own JavaScript in Node.

It must say the same as the server's Python and as the browser's engine. Not covered: Kotlin, the WebView, a phone."""
import difflib
import json
import os
import random
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from murmurink.speech import SAMPLE_RATE
from murmurink.speech.noticing import HoldingSettler, Judge, NoticingSession
from murmurink.speech.settling import Word

HERE = Path(__file__).parent
ROOT = HERE.parents[2]
BUILT = ROOT / "android" / "engine" / "build"
SPEECH = ROOT / "testdata" / "speech"
SAMPLES = ROOT / "web" / "engine" / "samples"
VOCABULARY = "في البيت كبير. قال، كتب كاتب؟ من إلى هذا «الذي» ذهب… يوم".split()

needs_engine = pytest.mark.skipif(not (BUILT / "khatt-engine").exists() or not (BUILT / "models").exists(),
                                  reason="not built: uv run python android/engine/build.py")


def node(script: str, *arguments: str, given=None) -> str:
    """What a script of this folder prints."""
    result = subprocess.run(["node", str(HERE / script), *map(str, arguments)], input=json.dumps(given), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


# --- Which words are shown while the speaker is followed

def recording(chance: random.Random) -> list:
    """Made-up steps: words come, change and are read again in another language, while a phrase is on hold or not."""
    steps, words, committed, now, language, hold = [], [], 0, 0.0, "ar", None
    for _ in range(chance.randint(5, 100)):
        now = round(now + chance.choice([0.02, 0.1, 0.3, 0.9]), 2)
        for _ in range(chance.choice([0, 0, 1, 1, 2])):
            start = words[-1]["end"] if words else 0.0
            words = words + [{"text": chance.choice(VOCABULARY), "start": round(start, 2), "end": round(max(now, start + 0.1), 2),
                              "language": language}]
        if chance.random() < 0.15:
            hold = None if hold is not None else round(max(0, now - chance.random() * 2), 2)
        if hold is not None and chance.random() < 0.2:
            language = chance.choice(["ar", "en", "ur"])
            steps.append(["readAgain", hold])
            words = [word if (word["start"] + word["end"]) / 2 < hold else
                     dict(word, text=chance.choice(VOCABULARY), language=language) for word in words]
            committed = sum((word["start"] + word["end"]) / 2 < hold for word in words)
        elif len(words) > committed and chance.random() < 0.3:
            place = chance.randrange(committed, len(words))
            words = words[:place] + [dict(words[place], text=chance.choice(VOCABULARY))] + words[place + 1:]
        if chance.random() < 0.1:
            committed = chance.randint(committed, len(words))
        steps.append(["update", now, words, committed, hold])
    return [*steps, ["finish", words]]


def answers_of_python(steps: list) -> list:
    settler, answers = HoldingSettler(), []
    for kind, *given in steps:
        if kind == "readAgain":
            settler.read_again(*given)
            continue
        if kind == "finish":
            transcript = settler.finish([Word(**word) for word in given[0]])
        else:
            now, words, committed, hold = given
            settler.hold = float("inf") if hold is None else hold
            transcript = settler.update(now, [Word(**word) for word in words], committed)
        answers.append({"settled": transcript.settled, "newest": transcript.newest, "times": [list(time) for time in transcript.times],
                        "languages": settler.languages_with(transcript.newest)})
    return answers


def test_words_are_held_as_in_python():
    chance = random.Random(7)
    given = [recording(chance) for _ in range(400)]
    for steps, got in zip(given, json.loads(node("following.mjs", given=given)), strict=True):
        assert got == answers_of_python(steps)


# --- Going over to another language

def clip(path: Path) -> np.ndarray:
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), "<i2")


@pytest.fixture(scope="module")
def clips() -> dict[str, list[Path]]:
    entries = [json.loads(line) for line in (SPEECH / "languages.jsonl").read_text().splitlines()]
    found = {language: [ROOT / "testdata" / entry["file"] for entry in entries if entry["language"] == language] for language in ("en", "ur")}
    arabic = [json.loads(line) for line in (SPEECH / "manifest.jsonl").read_text().splitlines()]
    return found | {"ar": [ROOT / "testdata" / entry["file"] for entry in arabic]}


@pytest.fixture(scope="module")
def mixed(clips, tmp_path_factory) -> list[Path]:
    """Recordings that go from one language to another, with pauses."""
    folder, pause = tmp_path_factory.mktemp("mixed"), np.zeros(round(0.8 * SAMPLE_RATE), np.int16)
    paths = []
    for number, languages in enumerate((("ar", "en", "ur"), ("ar", "ur", "ar"), ("ar", "ar"))):
        path = folder / f"{number}.wav"
        with wave.open(str(path), "wb") as file:
            file.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
            sounds = [part for place, one in enumerate(languages) for part in (clip(clips[one][number + place]), pause)]
            file.writeframes(np.concatenate(sounds).astype("<i2").tobytes())
        paths.append(path)
    return paths


@pytest.fixture(scope="module")
def stuttering(tmp_path_factory) -> Path:
    """Nine seconds of the Arabic sample with 20 ms of silence every 0.3 s, as on a busy phone. The name in its middle sounded like Urdu."""
    sound, path = clip(SAMPLES / "ar.wav")[:9 * SAMPLE_RATE], tmp_path_factory.mktemp("stuttering") / "ar.wav"
    size, gap = round(0.3 * SAMPLE_RATE), np.zeros(round(0.02 * SAMPLE_RATE), np.int16)
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        file.writeframes(np.concatenate([part for place in range(0, len(sound), size) for part in (sound[place:place + size], gap)]).astype("<i2").tobytes())
    return path


@needs_engine
def test_follows_the_speaker_as_python_does(mixed, stuttering):
    from murmurink.speech.tinyasr import Reader, TinyEngine

    engine = TinyEngine()
    if not engine.notices():
        pytest.skip("not all models are installed: uv run python -m murmurink.speech.setup")
    start = json.dumps({"language": "ar", "others": {"en": [], "ur": []}})
    turned, paths = 0, [*mixed, stuttering]
    for path, line in zip(paths, node("raw.mjs", start, *paths).splitlines(), strict=True):
        got = [(event["language"], round(event["start"], 3)) for answer in json.loads(line) for event in answer["events"] if event["type"] == "turn"]
        turns = []

        def read(language, start=0.0):
            turns.append((language, round(start, 3)))
            return Reader(engine.model(language), (), start)

        session = NoticingSession("ar", read, Judge(engine.detector, {one: engine.model(one).try_on for one in ("ar", "en", "ur")}))
        sound = clip(path).astype(np.float32) / 32768
        for place in range(0, len(sound), 1600):
            session.feed(sound[place:place + 1600])
        session.finish()
        assert got == turns[1:]  # the first one is the start
        turned += len(got)
    assert turned >= 3 and got == [], "the last recording is all Arabic"


# --- Expected phrases

@needs_engine
def test_expected_phrases_are_preferred():
    """The clip and the phrases of tests/engine/test_same_as_python.py: a phrase that is nearly the same wins, others change nothing."""
    entries = [json.loads(line) for line in (SPEECH / "languages.jsonl").read_text().splitlines()]
    path = next(entry["file"] for entry in entries if entry["id"] == "en_fleurs_3")
    texts = []
    for expected in ([], ["interpersonal communications"], ["Assalamu alaikum", "Hyderabad"] * 500):
        start = json.dumps({"language": "en", "expected": expected, "others": {}})
        answers = json.loads(node("raw.mjs", start, ROOT / "testdata" / path))
        texts.append(" ".join(word["text"] for answer in answers for event in answer["events"] if event["type"] == "commit"
                              for word in event["words"]))
    plain, near, other = texts
    assert "interpersonal communication." in plain and "interpersonal communications" in near
    assert other == plain


# --- Words that were said once

# Language, level, bytes in each piece, silence before the sound. At these moments an earlier version wrote a word twice.
AT_THE_END = [("en", 5, 1280, 16640), ("en", 3, 5120, 5120), ("en", 5, 3200, 2560)]  # of a sentence
AT_A_CUT = [("ar", 4, 3200, 19200), ("ar", 1, 1280, 15360), ("ar", 4, 640, 24320)]  # of a long sentence


def words_at(timings: list, folder: Path = SAMPLES) -> list[list[str]]:
    """The final words, without marks."""
    given = [{"clip": str(folder / f"{language}.wav"), "start": {"language": language}, "level": level, "piece": piece, "silence": silence}
             for language, level, piece, silence in timings]
    return [["".join(filter(str.isalnum, text)).lower() for text, _, _ in json.loads(line)]
            for line in node("timings.mjs", given=given).splitlines()]


def twice(words: list[str]) -> list[str]:
    return [word for word, before in zip(words[1:], words, strict=False) if word == before]


@needs_engine
def test_no_word_is_written_twice():
    for words in words_at(AT_THE_END + AT_A_CUT):
        assert len(words) > 45 and not twice(words)


@needs_engine
@pytest.mark.parametrize(("word", "begin", "end", "timings"), [
    ("italian", 3.4, 3.92, [("en", 2, 3200, 6400), ("en", 5, 3200, 8320), ("en", 4, 3200, 3840)]),  # in a sentence
    ("instantly", 22.6, 23.38, [("en", 1, 3200, 5760), ("en", 4, 1280, 0), ("en", 5, 640, 6400)]),  # at its end
])
def test_a_word_that_was_said_twice_is_written_twice(tmp_path, word, begin, end, timings):
    """The sound of a word in the English sample comes again after a short pause."""
    sound = clip(SAMPLES / "en.wav")
    first, last = round(begin * SAMPLE_RATE), round(end * SAMPLE_RATE)
    pause = np.zeros(round(0.12 * SAMPLE_RATE), np.int16)
    with wave.open(str(tmp_path / "en.wav"), "wb") as file:
        file.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        file.writeframes(np.concatenate([sound[max(0, first - 8 * SAMPLE_RATE):last], pause, sound[first:last + 3 * SAMPLE_RATE]]).tobytes())
    for words in words_at(timings, tmp_path):
        assert twice(words) == [word]


# --- The page's work for each answer

def test_the_page_works_no_more_after_an_hour():
    """Before, one answer took 5 ms and one new word 15 ms on a laptop after an hour of speech, and a phone is slower."""
    result = json.loads(node("answers.mjs", "hour"))
    assert result["words"] > 8900
    for times in (result["answer"], result["word"]):
        assert times[-1] < 0.5, times


def test_a_busy_page_hears_all_waiting_answers_as_one():
    one_by_one, in_heaps = json.loads(node("answers.mjs", "busy"))
    assert (one_by_one["answers"], in_heaps["answers"]) == (3001, 61)  # with the last one, which ends the recording
    assert all(in_heaps[name] == one_by_one[name] for name in ("seconds", "settled", "ms"))


def test_forgetting_settled_words_changes_nothing():
    result = json.loads(node("answers.mjs", "forget"))
    assert result["isSame"] and result["transcripts"] > 40_000 and result["turns"] > 1000
    assert result["kept"] < 100 < result["most"]


# --- Pacing

def test_a_warm_phone_reads_more_rarely():
    """Cool, then hot, then cool again: never more than half of the time is work for long, and it comes back."""
    cool, warm, hot, cool_again = json.loads(node("pacing.mjs", 0.4, 0.8, 1.2, 0.4))
    assert cool[0] == 5 and cool_again[0] == 5
    assert hot[0] < warm[0] < 5
    assert all(busy <= 0.5 and changes == 0 for _, busy, changes in (cool, warm, hot, cool_again))


def test_the_level_is_the_highest_that_fits():
    """Coming from above and from below. Each level has its own measured work: once all were taken to cost 1.3 times more."""
    for share in (0.55, 0.6, 0.7, 0.85, 0.95, 1.05):
        from_above, _, from_below = json.loads(node("pacing.mjs", share, 3, share))
        assert from_above == from_below and from_above[1] > 0.5 / 1.3, share


# --- Which cores

@needs_engine
def test_each_recording_says_its_threads_and_cores():
    start = b'{"type":"start","language":"ar","recording":%d,"expected":[]}\n'
    result = subprocess.run([BUILT / "khatt-engine", BUILT / "models"], input=start % 1 + b'{"type":"cancel"}\n' + start % 2,
                            capture_output=True, timeout=60, env=os.environ | {"KHATT_LOG": "1"})
    lines = [line for line in result.stderr.decode().splitlines() if line.startswith("recording: ")]
    assert len(lines) == 2 and all(re.fullmatch(r"recording: \d threads on cores \[[\d, ]+\]", line) for line in lines), result.stderr


# --- A phone that is busy with something else

@needs_engine
# 20 and not 29: the page counts sound until it is read, and while the engine catches up more comes, here at twice the speed.
@pytest.mark.parametrize(("pause", "asked"), [(20, []), (32, ["too_slow"])])
def test_sound_waits_while_the_engine_is_held_up(pause, asked):
    """The page asks the speaker to stop only after 30 seconds, and all sound is read in any case."""
    result = json.loads(node("held.mjs", ROOT / "web" / "engine" / "samples" / "ar.wav", pause))
    assert result["asked"] == asked
    assert result["slow"][0] is True  # told before, after 5 seconds
    assert result["behind"] == pytest.approx(pause, abs=1)
    assert result["read"] == result["sent"]
    calm, held = result["texts"]
    alike = difflib.SequenceMatcher(None, calm, held).ratio()
    assert alike > 0.9 and held[:2] == calm[:2] and held[-2:] == calm[-2:], (calm, held)
    print(f"{len(calm)} words, {alike:.0%} alike")


# --- Harakat

@needs_engine
@pytest.mark.skipif(not (ROOT / "models" / "browser" / "manifest.json").exists(), reason="not built: uv run python browser/build.py")
def test_harakat_are_those_of_the_browser(tmp_path):
    """tests/engine/ compares the browser with Python. Both use 16-bit weights here, so they must agree on every word."""
    chance = random.Random(3)
    sentences = [entry["transcript"].split() for line in (SPEECH / "manifest.jsonl").read_text().splitlines()
                 if (entry := json.loads(line)).get("transcript")]
    odd = ["كِتاب", "مُحمّد", "ـعـلم", "Murmurink", "٢٠٢٦", "شكرًا", "شكراً", "ّ", "پاکستان", "ٱلله", "😀سلام"]
    sentences += [chance.sample(odd + VOCABULARY, 8) for _ in range(60)] + [[], [""], chance.choices(VOCABULARY[:2], k=300)]
    given = tmp_path / "sentences.json"
    given.write_text(json.dumps(sentences))
    assert json.loads(node("harakat.mjs", given)) == json.loads(node("../../engine/harakat.mjs", given))


# --- Mistakes

DAMAGED = [
    b"", b"{", b"null", b"[]", b"\xff\xfe\x00", b"7", b'{"type":7}', b'{"type":"dance"}', b"[" * 100_000,
    b'{"type":"load"}', b'{"type":"load","language":"xx","call":1}', b'{"type":"load","language":"../../etc/passwd","call":1}',
    b'{"type":"start","language":"ar"}', b'{"type":"start","language":"ar","recording":-1}',
    b'{"type":"start","language":"ar","recording":1,"expected":"no list"}', b'{"type":"start","language":"ar","recording":1,"others":[]}',
    b'{"type":"start","language":"ar","recording":1,"others":{"xx":[]}}', b'{"type":"start","language":"ar","recording":1,"pace":{"cap":1e99}}',
    b'{"type":"pace","pace":{}}', b'{"type":"marks","call":2}', b'{"type":"marks","call":2,"texts":[[1]]}',
    b'{"type":"learn","texts":[]}', b'{"type":"learn","texts":["","","","","",""]}', b'{"type":"page","height":10,"width":10}', b'{"type":"read"}',
    b"bytes AA==", b'{"type":"rows"}\nbytes AAAA',  # half a sample; rows of no photo
]
SEQUENCES = {
    "harakat with wrong numbers": [b'{"type":"load-harakat","call":1}'] + [b'{"type":"marks","call":2,"texts":%b}' % texts for texts in (
        b"7", b"[7]", b"[[]]", b"[[175]]", b"[[-1]]", b"[[1.5]]", b"[[" + b"1," * 5000 + b"1]]")],
    "photos that do not fit": [b'{"type":"learn","texts":[""],"call":3}'] + [b'{"type":"page","height":%b,"width":%b}' % size for size in (
        (b"0", b"5"), (b"5", b"0"), (b"-1", b"5"), (b"9999999999", b"9999999999"), (b"18446744073709551615", b"2"))],
    "too many rows": [b'{"type":"learn","texts":[""],"call":3}', b'{"type":"page","height":2,"width":4}', b'{"type":"rows"}\nbytes AAAA',
                      b'{"type":"rows"}\nbytes AAAAAAAAAAAAAAAA', b'{"type":"read"}'],
}


@needs_engine
def test_damaged_messages_give_errors_and_the_engine_lives_on():
    lines = [*DAMAGED, *(line for lines in SEQUENCES.values() for line in lines), b'{"type":"abilities","call":99}']
    result = subprocess.run([BUILT / "khatt-engine", BUILT / "models"], input=b"\n".join(lines) + b"\n", capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr.decode()
    answers = [json.loads(line) for line in result.stdout.splitlines()]
    problems = [answer for answer in answers if answer["type"] == "failed"]
    refused = len(DAMAGED) + 7 + 5 + 3  # all but the first line of each sequence, and one good page
    assert len(problems) == refused, [answer["reason"] for answer in problems]
    assert {answer["code"] for answer in problems} == {"bad_request"}
    assert any(answer.get("call") == 99 and answer["result"]["languages"] == ["ar", "en", "ur"] for answer in answers)


@needs_engine
def test_damaged_and_missing_files(tmp_path):
    """Every file cut off, empty, or full of nonsense: an error. Only changed numbers in harakat.bin cannot be noticed,
    because it holds nothing but numbers: then the marks are wrong, but the engine must live on."""
    names = {"ar.tzf": "load", "silero_vad.onnx": "load", "tinylid.bin": "start", "harakat.bin": "load-harakat", "characters.json": "load-harakat"}
    chance = np.random.default_rng(1)
    for name, order in names.items():
        whole = (BUILT / "models" / name).read_bytes()
        noise = bytearray(whole)
        for place in chance.integers(0, min(len(whole), 4096), 200):
            noise[place] ^= 0xFF
        for number, content in enumerate((None, b"", whole[:len(whole) // 2], bytes(noise))):
            folder = tmp_path / f"{name}-{number}"
            folder.mkdir()
            for other in (BUILT / "models").iterdir():
                if other.name != name:
                    (folder / other.name).symlink_to(other)
            if content is not None:
                (folder / name).write_bytes(content)
            message = {"type": order, "language": "ar", "recording": 1, "others": {"en": []}, "call": 5}
            lines = json.dumps(message).encode() + b"\n"
            unnoticed = name == "harakat.bin" and number == 3
            if unnoticed:
                lines += b'{"type":"marks","texts":[[5,9,12,7]],"call":6}\n'
            result = subprocess.run([BUILT / "khatt-engine", folder], input=lines, capture_output=True, timeout=60)
            assert result.returncode == 0, (name, number, result.stderr.decode())
            answers = [json.loads(line) for line in result.stdout.splitlines()]
            if unnoticed:
                assert [answer["type"] for answer in answers] == ["done", "done"] and len(answers[1]["result"][0]) == 4, answers
                continue
            [answer] = answers
            assert (answer["type"], answer["call"], answer.get("code") in ("file_damaged", "engine_broken")) == ("failed", 5, True), (name, number, answer)
