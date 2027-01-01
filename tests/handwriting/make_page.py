"""A written page made from the app's base font, so that the tests need no private handwriting."""
import numpy as np

from murmurink.handwriting.drawing import draw_word
from murmurink.handwriting.samples import Hand

TEXT = """ذهب نوح مع صديق كريم إلى السوق
وقال هذا يوم جميل جدا
ثم جلس تحت ظل شجرة كبيرة"""


def printed_hand(stroke: float = 4.0) -> Hand:
    """A hand that owns no samples and takes every letter from the base font."""
    return Hand(stroke, 90.0, 60.0, (0.45, 0.45), {"letter": [], "word": []}, {})


def make_page(text: str = TEXT, height: int = 150, width: int = 1500, hand: Hand | None = None) -> np.ndarray:
    """Dark writing on white paper, one row of the picture per line of text."""
    hand, lines = hand or printed_hand(), text.splitlines()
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


def rule_page(page: np.ndarray, darkness: float = 170, spacing: int = 75) -> np.ndarray:
    """Print a notebook's lines over a page: sloping, slightly curved, with a double margin on the left."""
    height, width = page.shape
    x, y = np.meshgrid(np.arange(width), np.arange(height))
    bend = 0.012 * x + 5 * np.sin(x / width * np.pi)
    level = np.abs((y - bend - 40) % spacing - spacing / 2)
    margin = np.minimum(np.abs(x - 60 - 0.01 * y), np.abs(x - 74 - 0.01 * y))
    # Two pixels wide with soft edges, as in a photo.
    rules = np.clip(2 - np.minimum(level, margin), 0, 1)
    return np.minimum(page, 245 - darkness * rules).astype(np.uint8)
