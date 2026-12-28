"""Tests for the likeness measure, using drawn shapes and the real test pages."""

import cv2
import numpy as np
import pytest

from likeness import distance, hinge_features, ink_mask, judge, reference_features
from build_handwriting import OUTPUT


def drawn_page(slant, seed=0):
    """Draw many short strokes with one slant, standing in for a writer."""
    generator = np.random.default_rng(seed)
    page = np.full((900, 1200, 3), 255, np.uint8)
    for x in range(60, 1100, 60):
        for y in range(60, 820, 80):
            height = int(generator.integers(30, 45))
            cv2.line(page, (x, y + height), (x + int(slant * height), y), (0, 0, 0), 4)
            cv2.ellipse(page, (x, y + height), (12, 7), 0, 0, 180, (0, 0, 0), 4)
    return page


def test_same_style_is_closer_than_other_style():
    upright, upright_again = hinge_features([drawn_page(0)]), hinge_features([drawn_page(0, seed=1)])
    slanted = hinge_features([drawn_page(0.6)])
    result = judge(upright_again, upright, [slanted])
    assert result["rank"] == 1
    assert result["margin"] > 0


def test_identical_writing_has_zero_distance():
    features = hinge_features([drawn_page(0)])
    assert distance(features, features) == 0


def test_picture_size_does_not_decide():
    page = drawn_page(0)
    small = cv2.resize(page, None, fx=0.7, fy=0.7, interpolation=cv2.INTER_AREA)
    reference = hinge_features([page])
    assert distance(hinge_features([small]), reference) < distance(hinge_features([drawn_page(0.6)]), reference)


def test_blank_page_is_refused():
    with pytest.raises(ValueError, match="Too little handwriting"):
        hinge_features([np.full((800, 800, 3), 255, np.uint8)])


def test_ruled_lines_are_removed():
    page = np.full((400, 1000), 255, np.uint8)
    cv2.line(page, (0, 200), (999, 200), 0, 2)
    assert ink_mask(page).sum() == 0


@pytest.mark.skipif(not (OUTPUT / "manifest.jsonl").exists(), reason="test pages not built")
def test_real_heldout_pages_mostly_find_their_writer():
    manifest = OUTPUT / "manifest.jsonl"
    source, heldout = (reference_features(manifest, split) for split in ("source", "heldout"))
    wins = 0
    for writer, features in heldout.items():
        others = [other for name, other in source.items() if name != writer]
        wins += judge(features, source[writer], others)["rank"] == 1
    assert wins >= 0.8 * len(heldout)
