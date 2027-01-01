"""Going over to another language: the rules with made-up sound, then the real recogniser on recorded speech."""
import numpy as np
import pytest

from murmurink.speech import SAMPLE_RATE
from murmurink.speech.noticing import Judge, NoticingSession
from murmurink.speech.settling import Word
from speech_clips import chunks, read_clip

# Made-up sound: silence is 0, and each language has a loudness of its own. A word takes 0.4 seconds.
LOUDNESS = {"ar": 0.1, "en": 0.2, "ur": 0.3}
WORD = 0.4


def sound(*parts):
    """Parts such as ("en", 2.0): two seconds of English. The language of a pause is None."""
    return np.concatenate([np.full(round(seconds * SAMPLE_RATE), LOUDNESS.get(language, 0), np.float32)
                           for language, seconds in parts])


class FakeHearing:
    """Knows the language by its loudness, and is as sure as `sure` says."""

    def __init__(self, sure=0.99):
        self.sure = sure
        self.asked = 0

    def speech(self, pcm):
        return pcm[pcm > 0]

    def chances(self, pcm, languages):
        self.asked += 1
        spoken = most(pcm)
        return {one: self.sure if one == spoken else (1 - self.sure) / (len(languages) - 1) for one in languages}


def most(pcm):
    """The language that takes most of this sound."""
    return max(LOUDNESS, key=lambda one: np.sum(np.isclose(pcm, LOUDNESS[one])))


def try_on(language, tried):
    def read(pcm):
        tried.append(language)
        letter = "x" if language == "en" else "\u0627"
        return [(letter, -0.1 if most(pcm) == language else -2.0)] * int(len(pcm) / SAMPLE_RATE / 0.1)
    return read


class FakeReader:
    """Writes a word for every 0.4 seconds of speech: which one it is, in the language spoken and in that of the reader."""

    def __init__(self, language, start=0.0):
        self.language, self.start = language, start
        self.pcm = np.zeros(0, np.float32)
        self.committed = []

    def push(self, pcm):
        self.pcm = np.concatenate([self.pcm, pcm])

    def finish(self):
        self.committed = self.words

    @property
    def words(self):
        size, words = round(WORD * SAMPLE_RATE), []
        places = np.flatnonzero(self.pcm)
        for place in range(size, len(places) + 1, size):
            first, last = self.start + places[place - size] / SAMPLE_RATE, self.start + places[place - 1] / SAMPLE_RATE
            words.append(Word(f"{most(self.pcm[places[place - size:place]])}-{round(first / WORD)}", first, last, self.language))
        return words


@pytest.fixture
def tried():
    """The languages whose recognisers were asked in a check."""
    return []


@pytest.fixture
def record(tried):
    """Play a sound; returns the session, all transcripts, and the final one."""
    def play(language, pcm, sure=0.99, step=320):
        judge = Judge(FakeHearing(sure), {one: try_on(one, tried) for one in LOUDNESS})
        session = NoticingSession(language, FakeReader, judge)
        seen = [transcript for start in range(0, len(pcm), step) if (transcript := session.feed(pcm[start:start + step]))]
        seen.append(session.finish())
        check(seen)
        return session, seen, seen[-1]
    return play


def check(seen):
    """What must hold for every recording."""
    settled = []
    for transcript in seen:
        assert transcript.settled[:len(settled)] == settled, "a settled word changed"
        assert len(transcript.languages) == len(transcript.settled) + len(transcript.newest)
        assert len(transcript.times) == len(transcript.settled)
        settled = transcript.settled


def uses(seen):
    """The languages in use, one after the other."""
    return [one.language for i, one in enumerate(seen) if i == 0 or one.language != seen[i - 1].language]


def written_wrongly(transcript):
    """Words that were read in another language than they were spoken in."""
    return [text for text, language in zip(transcript.settled, transcript.languages) if not text.startswith(language)]


def words_in(pcm):
    """All words of a sound, when it is read at once."""
    reader = FakeReader("ar")
    reader.push(pcm)
    return reader.words


@pytest.mark.parametrize("step", [320, 1600, 7000, 48_000])
def test_follows_the_speaker_and_loses_no_word(record, step):
    pcm = sound((None, 0.6), ("ar", 4), (None, 0.8), ("en", 2.4), (None, 0.7), ("ur", 3.2), (None, 1.5), ("ar", 1.2))
    _, seen, final = record("ar", pcm, step=step)
    assert uses(seen) == ["ar", "en", "ur", "ar"]
    assert written_wrongly(final) == []
    assert final.settled == [word.text for word in words_in(pcm)]
    assert final.times == sorted(final.times)


def test_one_language_never_asks_the_recognisers(record, tried):
    _, seen, final = record("en", sound(*[("en", 3), (None, 0.7)] * 5))
    assert uses(seen) == ["en"] and set(final.languages) == {"en"}
    assert tried == []


def test_words_in_the_chosen_language_are_not_held_back(record):
    """When it is clear, the words of a phrase settle as early as in a recording that notices nothing."""
    _, seen, _ = record("ar", sound(("ar", 6)))
    assert any(transcript.settled for transcript in seen[:-1])


def test_a_word_of_another_language_inside_a_phrase_changes_nothing(record):
    quoted = [("ar", 1.6), ("en", 0.8), ("ar", 1.6), ("en", 0.4), ("ar", 2)]
    _, seen, _ = record("ar", sound(*quoted, (None, 0.8), *quoted))
    assert uses(seen) == ["ar"]


@pytest.mark.parametrize("seconds", [0.5, 0.8, 1.2])
def test_a_few_words_between_pauses_change_nothing(record, tried, seconds):
    _, seen, final = record("ar", sound(("ar", 2), (None, 0.8), ("en", seconds), (None, 0.8), ("ar", 2)))
    assert uses(seen) == ["ar"]
    assert "en-7" in final.settled, "it is written all the same"
    assert tried == []


def test_the_way_back_is_shorter(record):
    """A short phrase in the chosen language is enough to come back to it, also at the very end."""
    pcm = sound(("ar", 2), (None, 0.8), ("en", 2), (None, 0.8), ("ar", 0.8))
    for silence in (1.0, 0.0):
        _, seen, final = record("ar", np.concatenate([pcm, sound((None, silence))]))
        assert uses(seen) == ["ar", "en", "ar"] and written_wrongly(final) == []


def test_a_doubt_alone_changes_nothing(record, tried):
    """The small model leans to another language, but the recogniser of the present one reads the sound well."""
    judge = Judge(FakeHearing(), {one: lambda _, one=one: tried.append(one) or [("x" if one == "en" else "\u0627", -0.1 if one == "ar" else -1.0)] * 30
                                  for one in LOUDNESS})
    session = NoticingSession("ar", FakeReader, judge)
    for chunk in chunks(sound(("en", 3))):
        session.feed(chunk)
    assert session.finish().language == "ar"
    assert "en" in tried


def test_urdu_that_is_written_in_latin_letters_speaks_for_english():
    readers = {"ar": lambda _: [], "en": lambda _: [], "ur": lambda _: [("hello", -0.1)] * 20}
    judge = Judge(FakeHearing(0.4), readers)
    assert judge.language(sound(("en", 2)), "ur", "ur") == ("en", False)


@pytest.mark.parametrize("seconds, urdu, arabic, chosen, expected", [
    (1.6, -0.2, -0.7, "ar", "ur"),
    (1.6, -0.5, -0.9, "ar", "ar"),  # Urdu is the better guess, but it does not read this well
    (1.6, -0.3, -0.35, "ar", "ar"),  # Arabic reads it nearly as well, and this may be just a name
    (2.4, -0.3, -0.35, "ar", "ur"),  # but not that much speech
    (1.6, -0.5, -0.9, "ur", "ur"),  # the way back to the chosen language stays easy
])
def test_a_language_is_left_only_for_one_that_is_read_well(seconds, urdu, arabic, chosen, expected):
    readers = {one: lambda _, likely=likely: [("\u0627", likely)] * 14 for one, likely in (("ar", arabic), ("en", -1.0), ("ur", urdu))}
    assert Judge(FakeHearing(0.98), readers).language(sound(("ur", seconds)), "ar", chosen) == (expected, False)


def test_only_as_much_sound_is_kept_as_is_needed(record):
    session, _, _ = record("ar", sound(("ar", 30)), step=1600)
    assert len(session.sound) < 2 * SAMPLE_RATE


def test_nothing_after_the_end(record):
    session, _, final = record("ar", sound(("ar", 1)))
    assert session.finish() == final
    with pytest.raises(RuntimeError):
        session.feed(np.zeros(320, np.float32))


# --- The real recogniser

@pytest.fixture(scope="module")
def follow(engine):
    """Recorded clips one after the other with pauses, in a recording that begins in `language`."""
    if not engine.notices():
        pytest.skip("not all models are installed: uv run python -m murmurink.speech.setup")
    pause = np.zeros(round(0.8 * SAMPLE_RATE), np.float32)

    def play(language, *clips):
        session = engine.open(language, others={one: [] for one in engine.languages() if one != language})
        audio = np.concatenate([part for clip in clips for part in (read_clip(*clip)[0], pause)])
        seen = [transcript for chunk in chunks(audio) if (transcript := session.feed(chunk))] + [session.finish()]
        check(seen)
        return seen
    return play


ARABIC, ENGLISH, URDU = ("fleurs_01",), ("en_fleurs_1", "languages.jsonl"), ("ur_fleurs_2", "languages.jsonl")


def test_three_real_languages(follow):
    seen = follow("ar", ARABIC, ENGLISH, URDU, ("fleurs_15",))
    assert uses(seen) == ["ar", "en", "ur", "ar"]
    words = list(zip(seen[-1].settled, seen[-1].languages))
    assert all(any("a" <= letter <= "z" for letter in word.lower()) or not any(map(str.isalpha, word))
               for word, language in words if language == "en")


def test_the_wrong_language_was_chosen(follow):
    assert uses(follow("ur", ENGLISH))[-1] == "en"
    assert uses(follow("en", ARABIC))[-1] == "ar"


@pytest.mark.parametrize("language, clips", [
    ("ar", [("fleurs_01",), ("fleurs_15",), ("cv_male_10",), ("pause_1",), ("silence",)]),
    ("en", [(f"en_fleurs_{number}", "languages.jsonl") for number in range(1, 5)]),
    ("ur", [(f"ur_fleurs_{number}", "languages.jsonl") for number in range(1, 6)]),
])
def test_one_real_language_stays(follow, language, clips):
    assert uses(follow(language, *clips)) == [language]
