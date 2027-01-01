"""Strokes that are not in the text must not be learned as parts of letters."""
import cv2
import numpy as np
import pytest

from murmurink.handwriting.base_font import BaseFont
from murmurink.handwriting.cutting import INK, Found, cut_line
from murmurink.handwriting.drawing import draw_word
from murmurink.handwriting.learning import has_vowel_marks
from tests.handwriting.make_page import printed_hand

STROKE = 4.0


def drawn_letters(text):
    """Separate letters from right to left in wide places, with where each is."""
    hand, line = printed_hand(STROKE), np.zeros((170, 90 * len(text)), np.float32)
    found = []
    for number, letter in enumerate(text):
        drawing, middle = draw_word(hand, letter, 0), line.shape[1] - 90 * number - 45
        rows, columns = drawing.ink.shape
        top, left = 100 - int(drawing.base), middle - columns // 2
        line[top:top + rows, left:left + columns] = drawing.ink
        found.append(Found(left, left + columns, 0.0))
        if number < len(text) - 1:
            found.append(Found(middle - 46, middle - 44, 0.0))  # the space
    return line, found


def cut(line, found, text, vowel_marks):
    return cut_line(line, " ".join(text), found, STROKE, BaseFont(), vowel_marks)


def test_harakat_are_neither_dots_nor_letters():
    text = "بدنرب"
    line, found = drawn_letters(text)
    clean = cut(line, found, text, True)
    assert all(piece.marks for group in clean.groups for piece in group.pieces if piece.letter.mark)
    with_harakat = line.copy()
    for number in range(len(text)):
        middle = line.shape[1] - 90 * number - 45
        cv2.line(with_harakat, (middle - 14, 32), (middle + 14, 24), 1.0, int(STROKE))  # a fatha
        cv2.line(with_harakat, (middle - 14, 158), (middle + 14, 150), 1.0, int(STROKE))  # a kasra
    harakat = (with_harakat > INK) & (line <= INK)
    result = cut(with_harakat, found, text, True)
    assert len(result.groups) == len(clean.groups)
    for group in result.groups:
        kept = np.isin(result.labels, group.labels + [c for p in group.pieces for c in p.marks])
        assert not (kept & harakat).any()


def test_a_comma_that_the_reader_missed_is_not_part_of_a_letter():
    text = "دبر"
    line, found = drawn_letters(text)
    box = found[2]  # the ba
    with_comma = line.copy()
    x = int(box.right) + 12
    cv2.ellipse(with_comma, (x + 6, 85), (6, 18), 0, 90, 270, 1.0, int(STROKE))
    comma = (with_comma > INK) & (line <= INK)
    result = cut(with_comma, found, text, False)
    for group in result.groups:
        assert not (np.isin(result.labels, group.labels) & comma).any()


def test_a_shadda_beside_a_kaf_is_not_part_of_it():
    word = draw_word(printed_hand(STROKE), "كر", 0).ink
    line = np.pad(word, 40)
    left, right = np.flatnonzero((line > INK).any(0))[[0, -1]]
    middle, top = (left + right) // 2, np.flatnonzero((line > INK).any(1))[0]
    found = [Found(middle, right, 0.0), Found(left, middle, 0.0)]
    with_shadda = line.copy()
    x, y = int(right) + 4, int(top) + 8
    cv2.line(with_shadda, (x, y), (x + 5, y + 5), 1.0, int(STROKE))
    shadda = (with_shadda > INK) & (line <= INK)
    result = cut_line(with_shadda, "كر", found, STROKE, BaseFont(), True)
    assert not (np.isin(result.labels, result.groups[0].labels) & shadda).any()


@pytest.mark.parametrize("read, marked", [("الذَّكاءُ", True), ("الذكاء الصناعي مفيد جدًا", False), ("", False)])
def test_vowel_marks_are_noticed(read, marked):
    assert has_vowel_marks(read) == marked
