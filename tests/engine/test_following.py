"""Following the speaker into another language, in the browser's program: the same turns and nearly the same words as in
Python (murmurink/speech/noticing.py). The rules in the program are those of the Android app: following.rs."""
import json
import subprocess
import wave
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pytest

from murmurink.speech import SAMPLE_RATE
from murmurink.speech.noticing import Judge, NoticingSession

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
TESTDATA = ROOT / "testdata"
SPEECH = TESTDATA / "speech"
MANIFEST = ROOT / "models" / "browser" / "manifest.json"
CHUNK = 1600
PAUSE = np.zeros(round(0.8 * SAMPLE_RATE), np.int16)
# Which languages follow each other, with a pause between them.
MIXED = [("ar", "en", "ur"), ("ar", "ur", "ar"), ("ar", "ar"), ("en", "ar", "en"), ("ur", "en", "ar"), ("en", "en")]

pytestmark = [
    pytest.mark.skipif(not MANIFEST.exists() or "detector" not in json.loads(MANIFEST.read_text()),
                       reason="Run once: uv run python browser/build.py"),
    pytest.mark.skipif(not (SPEECH / "languages.jsonl").exists(), reason="testdata/ is not here"),
]


def follow(paths: list[Path], **order) -> list[dict]:
    """What tests/engine/follow.mjs says about each recording."""
    result = subprocess.run(["node", str(HERE / "follow.mjs"), json.dumps(order), *map(str, paths)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return [json.loads(line) for line in result.stdout.splitlines()]


def clip(path: Path) -> np.ndarray:
    with wave.open(str(path)) as file:
        return np.frombuffer(file.readframes(file.getnframes()), "<i2")


def write(path: Path, sound: np.ndarray) -> Path:
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, SAMPLE_RATE, 0, "NONE", ""))
        file.writeframes(sound.astype("<i2").tobytes())
    return path


@pytest.fixture(scope="module")
def clips() -> dict[str, list[Path]]:
    entries = [json.loads(line) for line in (SPEECH / "languages.jsonl").read_text().splitlines()]
    found = {language: [TESTDATA / entry["file"] for entry in entries if entry["language"] == language] for language in ("en", "ur")}
    arabic = [json.loads(line) for line in (SPEECH / "manifest.jsonl").read_text().splitlines()]
    return found | {"ar": [TESTDATA / entry["file"] for entry in arabic]}


@pytest.fixture(scope="module")
def in_python():
    """Reads a recording with the server's engine: turns, words and their languages."""
    from murmurink.speech.tinyasr import Reader, TinyEngine
    engine = TinyEngine()
    if not engine.notices():
        pytest.skip("not all models are installed: uv run python -m murmurink.speech.setup")

    def read_all(path: Path, chosen: str, languages=("ar", "en", "ur")) -> tuple[list, list[str], list[str]]:
        turns = []

        def read(language, start=0.0):
            turns.append([language, round(start, 3)])
            return Reader(engine.model(language), (), start)

        session = NoticingSession(chosen, read, Judge(engine.detector, {one: engine.model(one).try_on for one in languages}))
        sound = clip(path).astype(np.float32) / 32768
        for place in range(0, len(sound), CHUNK):
            session.feed(sound[place:place + CHUNK])
        transcript = session.finish()
        return turns[1:], transcript.settled, transcript.languages  # the first turn is the start

    return read_all


def alike(one: list[str], other: list[str]) -> float:
    return SequenceMatcher(None, one, other, autojunk=False).ratio()


def test_the_same_turns_as_in_python(clips, in_python, tmp_path):
    turned = 0
    for number, languages in enumerate(MIXED):
        parts = [part for place, one in enumerate(languages) for part in (clip(clips[one][(number + place) % 4]), PAUSE)]
        path = write(tmp_path / f"{number}.wav", np.concatenate(parts))
        chosen = languages[0]
        [got] = follow([path], language=chosen, others=[one for one in ("ar", "en", "ur") if one != chosen])
        turns, words, spoken = in_python(path, chosen)
        print(languages, turns, f"{alike(got['words'], words):.0%} the same words, {got['memory'] / 1e6:.0f} MB")
        assert [[language, round(start, 3)] for language, start in got["turns"]] == turns, languages
        assert alike(got["words"], words) > 0.85
        assert alike(got["languages"], spoken) > 0.95
        turned += len(turns)
    assert turned >= 6


def test_one_language_stays_one(clips):
    """Nobody is followed into a language that is not spoken."""
    for language in ("ar", "en", "ur"):
        others = [one for one in ("ar", "en", "ur") if one != language]
        for path, got in zip(clips[language][:4], follow(clips[language][:4], language=language, others=others), strict=True):
            assert got["turns"] == [], path.name
            assert set(got["languages"]) == {language}


def test_only_into_languages_that_are_there(clips, in_python, tmp_path):
    """Without the Urdu pack nobody is followed into Urdu, as on a server without it."""
    path = write(tmp_path / "mixed.wav", np.concatenate([clip(clips["ar"][0]), PAUSE, clip(clips["ur"][0]), PAUSE, clip(clips["en"][1])]))
    [got] = follow([path], language="ar", others=["en"])
    turns, _, spoken = in_python(path, "ar", ("ar", "en"))
    assert [[language, round(start, 3)] for language, start in got["turns"]] == turns
    assert set(got["languages"]) == set(spoken) <= {"ar", "en"}


def test_helpers_change_nothing(clips, tmp_path):
    path = write(tmp_path / "mixed.wav", np.concatenate([clip(clips["ar"][1]), PAUSE, clip(clips["en"][0])]))
    [alone] = follow([path], language="ar", others=["en"])
    [helped] = follow([path], language="ar", others=["en"], program="engine-relaxed-threads", helpers=1)
    assert [alone[name] for name in ("turns", "words", "languages", "times")] == [helped[name] for name in ("turns", "words", "languages", "times")]
