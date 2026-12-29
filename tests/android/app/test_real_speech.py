"""Live dictation on the phone with the real engine: a public recording takes the place of the microphone.

As test_app.py; the engine must be in the app. Prints what was written: `pytest -s`.
"""
import json
import re

import pytest
from conftest import ROOT, put, put_backup, run, told

SAMPLES = ROOT / "web" / "engine" / "samples"
LANGUAGES = ROOT / "testdata" / "speech" / "languages"


def dictate(language: str, clip, **wishes: str) -> str:
    """The text on the page after the recording."""
    put("clip.wav", clip.read_bytes())
    run("RealSpeech#dictates", language=language, **wishes)
    words = told()
    print(words)
    return re.search(r"^text: (.*)$", words, re.MULTILINE)[1]


def share_found(expected: list[str], text: str) -> float:
    """The share of the expected words that are on the page."""
    words = re.findall(r"\w+", text.lower())
    return sum(word in words for word in expected) / len(expected)


def test_arabic_twice_in_a_handwriting(allowed, tmp_path):
    put_backup(tmp_path)
    text = dictate("ar", SAMPLES / "ar.wav", times="2", handwriting="yes")
    expected = [word for word, _ in json.loads((SAMPLES / "ar.json").read_text())["words"]]
    assert share_found(expected, text) > 0.6
    assert len(text.split()) > 1.5 * len(expected), "the second recording is missing"


def test_harakat(allowed):
    text = dictate("ar", SAMPLES / "ar.wav", harakat="yes")
    assert len(re.findall("[\u064b-\u0652]", text)) > len(text.split())


@pytest.mark.parametrize(("language", "clip"), [("en", "en_fleurs_1"), ("ur", "ur_fleurs_1")])
def test_other_languages(allowed, language, clip):
    text = dictate(language, LANGUAGES / f"{clip}.wav")
    said = next(line for line in map(json.loads, open(ROOT / "testdata/speech/languages.jsonl")) if line["id"] == clip)
    assert share_found(re.findall(r"\w+", said["transcript"].lower()), text) > 0.6


def test_speed_of_the_page(fresh, tmp_path):
    """No judgement, only numbers: a loop above about 500 ms means that JavaScript is not compiled."""
    put_backup(tmp_path)
    run("PageSpeed#measures")
    print(told())
