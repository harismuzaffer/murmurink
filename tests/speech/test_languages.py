"""English and Urdu with the real recogniser."""
import re
import shutil
from difflib import SequenceMatcher

import pytest

from khatt.speech.setup import FOLDER, MORE_LANGUAGES, languages
from khatt.speech.tinyasr import SpeechError, TinyEngine
from speech_clips import chunks, read_clip

pytestmark = pytest.mark.skipif(languages() != ["ar", "en", "ur"],
                                reason="not all languages are installed: uv run python -m khatt.speech.setup")
URDU_LETTERS = "ٹڈڑںےگچپہھ"


def words(text):
    return re.sub(r"[^\w\s]", " ", text.lower()).split()


@pytest.fixture(scope="module")
def heard(engine):
    """What was recognised and what was said, for all clips of each language."""
    texts = {}
    for language, count in (("en", 4), ("ur", 5)):
        recognised, spoken = [], []
        for number in range(1, count + 1):
            audio, reference = read_clip(f"{language}_fleurs_{number}", "languages.jsonl")
            session = engine.open(language)
            for chunk in chunks(audio):
                session.feed(chunk)
            recognised += session.finish().settled
            spoken.append(reference)
        texts[language] = " ".join(recognised), " ".join(spoken)
    return texts


@pytest.mark.parametrize("language", ["en", "ur"])
def test_most_words_are_right(heard, language):
    recognised, spoken = map(words, heard[language])
    right = sum(block.size for block in SequenceMatcher(None, recognised, spoken, autojunk=False).get_matching_blocks())
    print(f"{language}: {right} of {len(spoken)} words")
    assert right / len(spoken) > 0.75


def test_urdu_letters_are_not_replaced_by_arabic_ones(heard):
    """Every letter that Arabic lacks and that was spoken in the clips comes out somewhere."""
    recognised, spoken = heard["ur"]
    assert [letter for letter in URDU_LETTERS if letter in spoken and letter not in recognised] == []
    assert not set("كيى") & set(recognised), "Arabic forms of kaf and ya"


def test_other_languages_are_loaded_when_first_used(engine):
    fresh = TinyEngine()
    assert fresh.other is None
    english = fresh.open("en")
    assert fresh.other.language == "en"
    fresh.open("ur")
    assert fresh.other.language == "ur"
    english.feed(read_clip("en_fleurs_2", "languages.jsonl")[0][:16_000])  # its model must still be there
    assert english.finish() is not None


def test_a_language_without_its_pack_is_not_offered(tmp_path):
    folder = tmp_path / "tinyasr"
    shutil.copytree(FOLDER, folder, ignore=shutil.ignore_patterns("source", *MORE_LANGUAGES))
    engine = TinyEngine(folder)
    assert engine.languages() == ["ar"]
    with pytest.raises(SpeechError, match="khatt.speech.setup"):
        engine.open("en")
