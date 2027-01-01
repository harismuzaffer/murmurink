"""What separates generated pages from real ones? Likeness distance to the held-out page for several variants.

usage: likeness_parts.py WRITER [WRITER ...]      needs profiles saved by module_sheet.py
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "evaluation")]
import likeness

from khatt_data import load
from module_sheet import write_page
from murmurink.handwriting import imitation
from murmurink.handwriting.page import read_page


def as_grey(ink):
    return np.clip(252 - 170 * ink, 0, 255).astype(np.uint8)


def without_font(profile, words):
    """Words that are drawn without any letter of the base font."""
    from murmurink.handwriting.drawing import draw_word
    return [w for w in words if not any(s.from_font for s in draw_word(profile.hand, w, 0).samples)]


if __name__ == "__main__":
    table = {}
    for writer in map(int, sys.argv[1:]):
        real, text = load(writer, 2)
        source, source_text = load(writer, 1)
        target = likeness.hinge_features([real])
        profile = imitation.load(HERE / "out" / "profiles" / f"{writer:04d}")
        words = " ".join(text).split()
        own = without_font(profile, words)
        rows = lambda some: [" ".join(some[i:i + 9]) for i in range(0, len(some), 9)]  # noqa: E731
        pages = {
            "real page 1": source,
            "real page 1 after our cleaning": as_grey(read_page(source).ink),
            "real page 2 after our cleaning": as_grey(read_page(real).ink),
            "generated page 2": write_page(profile, text, 2600)[0],
            "generated page 1": write_page(profile, source_text, 2600)[0],
            "generated page 2, words without font letters": write_page(profile, rows(own), 2600)[0],
        }
        for name, page in pages.items():
            table.setdefault(name, []).append(likeness.distance(likeness.hinge_features([page]), target))
        table.setdefault("generated page 1 against real page 1", []).append(likeness.distance(
            likeness.hinge_features([pages["generated page 1"]]), likeness.hinge_features([source])))
    for name, values in table.items():
        print(f"{name:50s}", " ".join(f"{v:.3f}" for v in values), f" median {np.median(values):.3f}")
