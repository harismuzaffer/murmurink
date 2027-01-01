"""Drawing without a reader: every word must come out whole, and the same each time."""
import numpy as np
import pytest

from murmurink.handwriting.drawing import bend_to, draw_word, trim
from murmurink.handwriting.imitation import ImitatedHand, load
from murmurink.handwriting.letters import Letter
from murmurink.handwriting.samples import Repair, Sample
from tests.handwriting.make_page import printed_hand

WORDS = ["كلمة", "إلى،", "٢٠٢٦", "2026", "نصّ", ".", "؟", "Firefox", "(نص)", "وأصحابها", "العرب", "ء", "لا", "على"]


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("seed", range(4))
def test_no_word_comes_out_empty(word, seed):
    ink, _ = trim(draw_word(printed_hand(), word, seed))
    assert ink.max() > 0.8
    assert min(ink.shape) > 2


def test_every_letter_is_drawn_once():
    drawing = draw_word(printed_hand(), "وأصحابها", 0)
    assert "".join(letter.text for sample in drawing.samples for letter in sample.letters) == "وأصحابها"


@pytest.mark.parametrize("word", ["", "\u064b", "\U0001f600"])
def test_a_word_without_drawable_characters_is_refused(word):
    with pytest.raises(ValueError):
        ImitatedHand(printed_hand()).draw_word(word, 0)


def test_a_repair_keeps_a_bad_sample_out():
    hand = printed_hand()
    blot = Sample((Letter("و", False, False),), np.ones((30, 30), np.float32), 20.0)
    hand.samples[blot.letters] = [blot, hand.font_sample(blot.letters[0])]
    assert draw_word(hand, "و", 0).samples == [blot]
    hand.repairs["و"] = Repair([blot])
    assert draw_word(hand, "و", 0).samples != [blot]


def test_a_saved_hand_draws_the_same_ink(tmp_path):
    hand = printed_hand()
    own = Sample((Letter("و", False, False),), np.eye(40, dtype=np.float32), 25.5, cost=np.float64(0.25))
    hand.samples[own.letters] = [own]
    hand.repairs["نور"] = Repair([own], [Letter("ن", False, True)])
    ImitatedHand(hand).save(tmp_path)
    loaded = load(tmp_path)
    assert sorted(path.name for path in tmp_path.iterdir()) == ["ink.npz", "profile.json"]
    for word in ("و", "نور", "كلمة"):
        assert loaded.draw_word(word, 1) == ImitatedHand(hand).draw_word(word, 1)


def test_lone_waw_sits_at_the_same_height_in_every_word():
    hand = printed_hand()
    alone, first = (ImitatedHand(hand).draw_word(word, 0) for word in ("و", "ورد"))
    assert alone.height - alone.baseline == pytest.approx(first.height - first.baseline, abs=2)


def test_joining_does_not_distort_a_hamza_above_the_joint():
    """The mark over a narrow letter used to be torn when the joints differed in height."""
    hand = printed_hand()
    before = hand.font_sample(Letter("س", False, True))
    before.exit = (before.exit[0] - 6, before.exit[1] - 2)
    alef = hand.font_sample(Letter("أ", True, False))
    bent, _ = bend_to(before, alef, hand.stroke)

    def mark(ink):
        rows = np.flatnonzero((ink > 0.5).any(1))
        first = rows[: np.flatnonzero(np.diff(rows) > 1)[0] + 1]  # the hamza ends at the first gap
        return ink[first[0]:first[-1] + 1] > 0.5
    # The letter moves by a part of a pixel, which may add one row and changes the soft edge a little.
    assert abs(mark(bent).shape[0] - mark(alef.ink).shape[0]) <= 1
    assert mark(bent).sum() == pytest.approx(mark(alef.ink).sum(), rel=0.1)
