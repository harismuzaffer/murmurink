"""A written English page made from the app's base font, so that the tests need no private handwriting."""
import numpy as np

from murmurink.handwriting.english.drawing import as_written, draw_word
from murmurink.handwriting.english.samples import EnglishHand

TEXT = """Dear Anna, we went to the market
with a very good friend and bought
six jugs, some bread and 25 apples.
Then we sat down under a big tree."""


def printed_hand(stroke: float = 4.0, slant: float = 0.0) -> EnglishHand:
    """A hand that owns no samples and takes every letter from the base font."""
    return EnglishHand(stroke, 90.0, 60.0, slant, 30.0, {"letter": [6.0], "word": [24.0]}, joined=0.0, sway=0.0)


def make_page(text: str = TEXT, height: int = 130, width: int = 1300, slant: float = 0.0) -> np.ndarray:
    """Dark writing on white paper, one row of the picture per line of text."""
    hand, lines = printed_hand(slant=slant), text.splitlines()
    page = np.full((height * len(lines) + 80, width), 245.0)
    for row, line in enumerate(lines):
        left, baseline = 40, 40 + height * row + 75
        for word in line.split():
            drawing = draw_word(hand, word, 0)
            ink = as_written(drawing.ink, slant)
            top = baseline - int(drawing.base)
            page[top:top + ink.shape[0], left:left + ink.shape[1]] -= 190 * ink
            left += ink.shape[1] + 24
    return np.clip(page, 0, 255).astype(np.uint8)
