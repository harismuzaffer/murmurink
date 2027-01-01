"""Harakat on drawn words: at their letter, clear of the ink, and without moving any letter."""
import cv2
import numpy as np
import pytest

from murmurink.handwriting.drawing import FAINT, draw_word, trim
from murmurink.handwriting.harakat import (
    HARAKAT, ROOM_ABOVE, HarakatPen, find_letters, marks_of, stacks, without_harakat)
from murmurink.handwriting.imitation import ImitatedHand
from murmurink.handwriting.letters import clean, split_groups
from murmurink.handwriting.samples import Hand, Sample
from tests.handwriting.make_page import printed_hand

WORDS = ["مُدَرِّسَةٌ", "الشَّيْخُ", "لَأُعَلِّمَنَّكُمْ", "إِنَّ", "كِتَابًا", "يَتَثَاءَبُ", "جِدًّا", "هُدًى", "سُؤَالٍ", "لَا"]


@pytest.fixture(scope="module")
def hand() -> Hand:
    hand = printed_hand()
    hand.line_height = 170.0  # as much room as real writers leave for letters of this size
    return hand


def picture(ink) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(ink.png, np.uint8), cv2.IMREAD_UNCHANGED)[:, :, 3]


def added_marks(hand, word, seed=0):
    """The word's own ink on the larger sheet, and what the harakat added to it."""
    drawing = draw_word(hand, word, seed)
    marked, _ = HarakatPen(hand).add(drawing, word, seed)
    room = (marked.ink.shape[0] - drawing.ink.shape[0]) // 2
    letters = np.pad(drawing.ink, room)
    return letters, np.where(marked.ink > letters + 0.01, marked.ink, 0), marked.base


@pytest.mark.parametrize("word", WORDS)
@pytest.mark.parametrize("seed", range(3))
def test_letters_stay_and_marks_are_clear_of_them(hand, word, seed):
    letters, marks, _ = added_marks(hand, word, seed)
    near = cv2.dilate((letters > 0.5).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    assert (marks > 0.5).sum() > 30
    assert not (near & (marks > 0.5)).any()


@pytest.mark.parametrize("word", WORDS)
def test_every_mark_is_drawn(hand, word):
    _, marks, _ = added_marks(hand, word)
    pieces = cv2.connectedComponents((marks > 0.5).astype(np.uint8))[0] - 1
    strokes = {"\u064b": 2, "\u064d": 2}  # the two dammas of a tanwin may touch each other
    wanted = sum(strokes.get(c, 1) for c in word if c in HARAKAT)
    assert wanted <= pieces <= wanted + word.count("\u064c")


def test_a_fatha_is_above_and_a_kasra_below(hand):
    for word, side in (("بَ", -1), ("بِ", 1), ("رِ", 1), ("لَ", -1), ("إِ", 1), ("أُ", -1)):
        letters, marks, _ = added_marks(hand, word)
        rows = np.flatnonzero((letters > 0.5).any(1))
        middle = np.flatnonzero((marks > 0.5).any(1)).mean()
        assert (middle < rows.mean()) if side < 0 else (middle > rows.mean())


def test_marks_follow_the_order_of_the_letters(hand):
    _, marks, _ = added_marks(hand, "دَرَسَ")
    _, _, stats, middles = cv2.connectedComponentsWithStats((marks > 0.5).astype(np.uint8))
    assert len(stats) == 4
    assert np.diff(sorted(middles[1:, 0])).min() > 5


def test_marks_leave_room_for_the_line_above(hand):
    for word in WORDS:
        letters, marks, base = added_marks(hand, word)
        highest_letter = np.flatnonzero((letters > 0.5).any(1))[0]
        highest_mark = np.flatnonzero((marks > 0.5).any(1))[0]
        assert highest_mark >= min(base - ROOM_ABOVE * hand.line_height, highest_letter) - 2


def test_the_word_does_not_move_when_its_harakat_arrive(hand):
    writer = ImitatedHand(hand)
    for word in WORDS:
        bare, marked = (writer.draw_word(w, 5) for w in (without_harakat(word), word))
        # Marks may stick out over the space on the left; on the right the word gets that room.
        assert bare.advance - 0.01 <= marked.advance <= bare.advance + 15
        assert marked.baseline >= bare.baseline - 0.01
        assert marked.width >= bare.width


def test_the_same_word_and_seed_give_the_same_ink(hand):
    first, second = (ImitatedHand(hand).draw_word("مُدَرِّسَةٌ", 3) for _ in range(2))
    assert first == second


def test_a_word_without_harakat_is_only_its_letters(hand):
    ink, base = trim(draw_word(hand, "كتاب", 2))
    drawn = ImitatedHand(hand).draw_word("كتاب", 2)
    assert (picture(drawn) == np.round(ink * 255)).all()
    assert drawn.advance == drawn.width


@pytest.mark.parametrize("word", ["٢٠٢٦ً", "Firefoxَ", "(نَصٌّ)", "نَصٌّ،", "كـــتَاب", "َكتب", "هَٰذَا", "ﷲِ", "ءَ", "ىً"])
def test_unusual_words_are_drawn(hand, word):
    assert ImitatedHand(hand).draw_word(word, 0).width > 2


def test_marks_belong_to_the_cleaned_letters():
    word = "(كـــتَابٌ)"
    assert clean(word) == "(كتاب)"
    assert marks_of(word) == ["", "", "َ", "", "ٌ", ""]


def test_a_kasra_leaves_the_shadda_above():
    shadda, fatha, kasra = "\u0651", "\u064e", "\u0650"
    assert stacks(kasra + shadda) == [shadda, kasra]
    assert stacks(fatha + shadda) == [shadda + fatha]


@pytest.mark.parametrize("word", ["بيت", "سفن", "منهج", "كلمة", "صحيح", "فعلت", "لكن"])
def test_letters_are_found_inside_a_run(hand, word):
    """A run drawn from single letters, whose places are therefore known."""
    letters = split_groups(word)[0]
    drawing = draw_word(hand, word, 0)
    columns = np.flatnonzero(drawing.ink.max(0) > FAINT)
    run = Sample(tuple(letters), drawing.ink[:, columns[0]:columns[-1] + 1], drawing.base)
    found = find_letters(run, hand)
    for sample, move, place in zip(drawing.samples, drawing.moves, found):
        inside = np.array([[(sample.left_pad + sample.ink.shape[1] - sample.right_pad) / 2, sample.base]])
        middle = (inside @ move[:, :2].T + move[:, 2])[0, 0] - columns[0]
        assert place.tops[0, 0] - 3 < middle < place.tops[-1, 0] + 3
