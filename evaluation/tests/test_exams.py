"""Tests for the exam scripts, with stand-ins instead of the speech and handwriting models."""

import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

import exam_handwriting
import exam_speech


class FakeSession:
    """Says one more word on every feed. It changes a settled word when told to."""

    def __init__(self, breaks):
        self.breaks, self.words = breaks, []

    def feed(self, piece):
        self.words.append(f"w{len(self.words)}")
        if self.breaks and len(self.words) == 3:
            self.words[0] = "changed"
        return SimpleNamespace(settled=list(self.words), newest=["next"])

    def finish(self):
        return SimpleNamespace(settled=list(self.words), newest=[])


@pytest.mark.parametrize("breaks, expected", [(False, 0), (True, 1)])
def test_changed_settled_words_are_counted(breaks, expected):
    engine = SimpleNamespace(open=lambda: FakeSession(breaks))
    words, broken, live = exam_speech.recognise(engine, np.zeros(5 * exam_speech.PIECE, np.float32), paced=False)
    assert len(words) == 5 and live[-1] == "next"
    assert broken == expected


def test_paced_feed_loses_no_audio():
    pieces = []
    session = SimpleNamespace(feed=lambda piece: pieces.append(piece), finish=lambda: SimpleNamespace(settled=[]))
    samples = np.arange(5000, dtype=np.float32)
    exam_speech.recognise(SimpleNamespace(open=lambda: session), samples, paced=True)
    assert np.array_equal(np.concatenate(pieces), samples)


def test_rates_and_interval():
    table = [exam_speech.counts("واحد اثنان", "واحد ثلاثة"), exam_speech.counts("نعم لا", "نعم لا")]
    assert exam_speech.rates(table)[0] == 25
    assert exam_speech.with_interval(table)[0].strip().startswith("25.0% [0.0 to 50.0")


class BlockHand:
    """Draws every word as a black block."""

    line_height = 50.0

    def draw_word(self, word, seed):
        picture = np.zeros((30, 60, 4), np.uint8)
        picture[:, :, 3] = 255
        store = io.BytesIO()
        Image.fromarray(picture).save(store, "PNG")
        return SimpleNamespace(png=store.getvalue(), width=60, height=30, baseline=25.0, advance=60.0)


def test_words_wrap_and_none_go_missing():
    rows, times = exam_handwriting.draw_rows(BlockHand(), ["كلمة"] * 7, width=300)
    assert len(times) == 7
    assert sum((row == 0).sum() for row in rows) == 7 * 60 * 30
    assert exam_handwriting.as_page(rows, 50).shape[1] == 300


def test_line_picture_has_the_expected_width():
    line, _ = exam_handwriting.draw_line(BlockHand(), "نص من ست كلمات")
    assert line.shape[1] == exam_handwriting.LINE_WIDTH
