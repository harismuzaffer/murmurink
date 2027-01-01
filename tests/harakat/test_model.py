"""The model itself. Needs `python -m murmurink.harakat.setup`."""
import subprocess
import sys
import time

import pytest

import murmurink.harakat
from murmurink.harakat import setup
from murmurink.harakat.vowels import without_harakat

needs_model = pytest.mark.skipif(not murmurink.harakat.installed(), reason="run `python -m murmurink.harakat.setup` first")
SENTENCES = [
    "ذَهَبَ الْوَلَدُ إِلَى الْمَدْرَسَةِ",
    "هَلْ تُرِيدُ أَنْ نَذْهَبَ إِلَى السُّوقِ غَدًا؟",
    "قَرَأَ مُحَمَّدٌ الْكِتَابَ فِي الْبَيْتِ.",
]


@pytest.fixture(scope="module")
def vowels():
    return murmurink.harakat.load()


@needs_model
@pytest.mark.parametrize("sentence", SENTENCES)
def test_simple_sentences_are_right(vowels, sentence):
    assert " ".join(vowels.add(without_harakat(sentence).split())) == sentence


@needs_model
def test_other_scripts_and_numbers_pass_through(vowels):
    result = vowels.add(["كتبت", "25", "رسالة", "بـ", "Firefox", "في", "2026."])
    assert [result[i] for i in (1, 4, 6)] == ["25", "Firefox", "2026."]


@needs_model
def test_a_phrase_is_quick(vowels):
    words = "ذهب الولد إلى المدرسة صباحا ثم عاد إلى البيت سريعا".split()
    vowels.add(words)
    times = []
    for _ in range(5):
        start = time.perf_counter()
        vowels.add(words)
        times.append(time.perf_counter() - start)
    assert min(times) < 0.5  # about 0.04 seconds on a quiet computer; the limit allows for a busy one


@needs_model
def test_the_app_does_not_need_torch_for_it():
    code = "import sys, murmurink.harakat; murmurink.harakat.load().add(['نص']); assert 'torch' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=setup.FOLDER.parents[1])


def test_an_unfinished_installation_does_not_count(tmp_path):
    assert not setup.installed(tmp_path)
    (tmp_path / setup.STAMP).write_text(setup.SHA256)
    assert not setup.installed(tmp_path)
    (tmp_path / setup.WEIGHTS).touch()
    (tmp_path / setup.CHARACTERS).touch()
    assert setup.installed(tmp_path)
    (tmp_path / setup.STAMP).write_text("another version")
    assert not setup.installed(tmp_path)


def test_a_changed_file_is_refused(tmp_path):
    source = tmp_path / "ichkil.pt"
    source.write_bytes(b"something else")
    with pytest.raises(setup.SetupError, match="not the one"):
        setup.download(tmp_path / "copy.pt", source.as_uri())
    assert not (tmp_path / "copy.pt").exists()
