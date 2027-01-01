"""Cleaning a page: printed rules go, the writing on them stays."""
import cv2
import numpy as np
import pytest

from murmurink.handwriting.page import SOLID, line_centres, read_page, split_lines
from tests.handwriting.make_page import make_page, rule_page


@pytest.mark.parametrize("darkness", [90, 190])
def test_rules_are_erased_and_letters_stay_whole(darkness):
    page = make_page()
    wanted = read_page(page).ink > SOLID
    ink = read_page(rule_page(page, darkness)).ink > SOLID
    assert (ink & wanted).sum() > 0.95 * wanted.sum()
    # Pale rules make the pen look a little wider, so ink right beside a letter is not counted.
    near = cv2.dilate(wanted.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    assert (ink & ~near).sum() < 0.02 * wanted.sum()


def test_a_page_without_rules_is_not_changed():
    page = make_page()
    dark = page < 100
    assert (read_page(page).ink > SOLID)[dark].mean() > 0.99


def test_a_ruled_page_without_writing_is_blank():
    assert read_page(rule_page(np.full((900, 1200), 245.0))) is None


def test_the_pen_is_measured_without_the_rules():
    page = make_page()
    assert read_page(rule_page(page)).stroke == pytest.approx(read_page(page).stroke, abs=1)


def test_lines_do_not_keep_the_whole_page_in_memory():
    ink = read_page(make_page()).ink
    assert all(line.base is None for line in split_lines(ink, line_centres(ink, 3)))
