"""A written page made from the app's base font, so that the tests need no private handwriting."""
import numpy as np

from khatt.handwriting.drawing import draw_word
from khatt.handwriting.samples import Hand

TEXT = """ذهب نوح مع صديق كريم إلى السوق
وقال هذا يوم جميل جدا
ثم جلس تحت ظل شجرة كبيرة"""


def printed_hand(stroke: float = 4.0) -> Hand:
    """A hand that owns no samples and takes every letter from the base font."""
    return Hand(stroke, 90.0, 60.0, (0.45, 0.45), {"letter": [], "word": []}, {})


def make_page(text: str = TEXT, height: int = 150, width: int = 1500) -> np.ndarray:
    """Dark writing on white paper, one row of the picture per line of text."""
    hand, lines = printed_hand(), text.splitlines()
    page = np.full((height * len(lines) + 60, width), 245.0)
    for row, line in enumerate(lines):
        right, baseline = width - 40, 30 + height * row + 75
        for word in line.split():
            drawing = draw_word(hand, word, 0)
            rows, columns = drawing.ink.shape
            top, left = baseline - int(drawing.base), right - columns
            page[top:top + rows, left:right] -= 190 * drawing.ink
            right = left - 24
    return np.clip(page, 0, 255).astype(np.uint8)
