"""The real recogniser on recorded speech. Skipped when it is not installed."""
import gc
import os
import re
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest

from murmurink.speech.setup import LIBRARY
from murmurink.speech.tinyasr import SpeechError, TinyEngine
from speech_clips import chunks, read_clip

MARKS = re.compile(r"[^\w\s]")


def resident_mb() -> float:
    """Memory this process holds now (not its peak, which could never fall)."""
    with open("/proc/self/statm") as statm:
        return int(statm.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6


def transcripts(session, audio):
    """Every transcript the page would get, the final one last."""
    seen = [transcript for chunk in chunks(audio) if (transcript := session.feed(chunk))]
    return seen + [session.finish()]


def test_words_appear_before_the_speaker_stops(engine):
    audio, _ = read_clip("fleurs_15")
    seen = [bool(t and t.newest) for t in map(engine.open().feed, chunks(audio))]
    assert any(seen[:len(seen) // 2])


@pytest.mark.parametrize("clip", ["fleurs_01", "fleurs_15", "cv_male_10", "pause_1"])
def test_settled_words_never_change(engine, clip):
    audio, _ = read_clip(clip)
    settled = []
    for transcript in transcripts(engine.open(), audio):
        assert transcript.settled[:len(settled)] == settled
        settled = transcript.settled
    assert settled
    assert transcript.newest == []


def test_silence_gives_no_words(engine):
    audio, _ = read_clip("silence")
    assert transcripts(engine.open(), audio)[-1].settled == []


def test_calls_may_come_from_different_threads(engine):
    audio, _ = read_clip("cv_male_10")
    expected = transcripts(engine.open(), audio)[-1]
    session = engine.open()
    with ThreadPoolExecutor(1) as one, ThreadPoolExecutor(1) as other:
        for index, chunk in enumerate(chunks(audio)):
            (one if index % 2 else other).submit(session.feed, chunk).result()
        final = one.submit(session.finish).result()
    # Refresh times depend on the clock, so small differences are normal; losing words is not.
    assert abs(len(final.settled) - len(expected.settled)) <= 1


def test_dropped_sessions_give_their_memory_back(engine):
    """The browser may leave mid-sentence, so nobody calls finish()."""
    audio, _ = read_clip("cv_male_10")

    def abandon(count):
        for _ in range(count):
            session = engine.open()
            for chunk in chunks(audio[:2 * 16_000]):
                session.feed(chunk)
        del session
        gc.collect()

    abandon(10)  # let the allocator reach its working size
    before = resident_mb()
    abandon(60)
    assert resident_mb() - before < 15


def test_a_session_outlives_its_engine_variable():
    """Freeing the model before its session would crash the program."""
    session = TinyEngine().open()
    gc.collect()
    session.feed(np.zeros(320, np.float32))
    assert session.finish().settled == []


@pytest.mark.parametrize("pcm", [np.zeros(0, np.float32), np.zeros(1, np.float32), np.zeros(640, np.float64)[::2]])
def test_odd_chunks(engine, pcm):
    session = engine.open()
    assert session.feed(pcm) is None
    assert session.finish().settled == []


def test_finish_twice_and_feed_after_finish(engine):
    session = engine.open()
    assert session.finish() == session.finish()
    with pytest.raises(SpeechError):
        session.feed(np.zeros(320, np.float32))


def test_expected_phrases_are_preferred(engine):
    """The speaker says "interpersonal communication"; a phrase that is nearly the same wins, others change nothing."""
    audio, _ = read_clip("en_fleurs_3", "languages.jsonl")
    texts = []
    for expected in ([], ["interpersonal communications"], ["Assalamu alaikum", "Hyderabad"] * 500):
        session = engine.open("en", expected)
        for chunk in chunks(audio):
            session.feed(chunk)
        texts.append(" ".join(session.finish().settled).lower())
    plain, near, other = texts
    assert "interpersonal communication." in plain and "interpersonal communications" in near
    assert other == plain


def test_an_old_installation_is_explained(tmp_path):
    (tmp_path / LIBRARY).touch()
    (tmp_path / "version.txt").write_text("older")
    with pytest.raises(SpeechError, match="too old.*murmurink.speech.setup"):
        TinyEngine(tmp_path)


def test_a_missing_installation_is_explained(tmp_path):
    with pytest.raises(SpeechError, match="murmurink.speech.setup"):
        TinyEngine(tmp_path)
