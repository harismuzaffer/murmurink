"""English and Urdu with the real recogniser."""
import re
import shutil
from difflib import SequenceMatcher

import pytest

from murmurink.speech.setup import FOLDER, MORE_LANGUAGES, languages
from murmurink.speech.tinyasr import SpeechError, TinyEngine
from speech_clips import chunks, read_clip

pytestmark = pytest.mark.skipif(languages() != ["ar", "en", "ur"],
                                reason="not all languages are installed: uv run python -m murmurink.speech.setup")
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


def test_recordings_in_two_languages_at_once(engine):
    """While one recording gets its last words, the next may have started in another language."""
    english, urdu = engine.open("en"), engine.open("ur")
    for session, clip in ((english, "en_fleurs_2"), (urdu, "ur_fleurs_2")):
        session.feed(read_clip(clip, "languages.jsonl")[0][:32_000])
    assert english.finish().settled and urdu.finish().settled


def test_a_language_without_its_pack_is_not_offered(tmp_path):
    folder = tmp_path / "tinyasr"
    shutil.copytree(FOLDER, folder, ignore=shutil.ignore_patterns("source", *MORE_LANGUAGES))
    engine = TinyEngine(folder)
    assert engine.languages() == ["ar"] and not engine.notices()
    assert engine.open(others={"en": []}).finish().languages == []  # goes on as an ordinary recording
    with pytest.raises(SpeechError, match="murmurink.speech.setup"):
        engine.open("en")
