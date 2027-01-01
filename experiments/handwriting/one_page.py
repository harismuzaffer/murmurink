"""How much worse is a hand learned from one page than from two?

usage: one_page.py OUT.png WRITER [WRITER ...] [--one]
Lost letters are counted by the module's own reader on words that were not repaired beforehand.
"""
import sys
import time
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "evaluation")]
import likeness

from demo import label
from khatt_data import load
from module_sheet import font_share, write_page
from murmurink.handwriting import imitation
from murmurink.handwriting.drawing import draw_word
from murmurink.handwriting.learning import COMMON_WORDS, LOST, read_back
from murmurink.handwriting.letters import clean
from murmurink.handwriting.reader import Reader

TEXT = ["نص حكيم له سر قاطع وذو شأن عظيم مكتوب على ثوب", "أخضر ومغلف بجلد أزرق خرج الشيخ صباحا إلى السوق مع ضيف كريم",
        "فاشترى خبزا وتفاحا وبيضا وثلاث حبات من الجوز", "الماء والغذاء والسماء شاحبا يضحك الصديق ويكتب"]
ONE_PAGE_ONLY = "--one" in sys.argv
CHECKED = [w for w in " ".join(TEXT).split() if clean(w) not in COMMON_WORDS]


def lost_share(profile, reader):
    """Share of samples in which the reader misses a letter, over the first two variants of each word."""
    lost = total = 0
    for seed in (0, 1):
        for i in range(0, len(CHECKED), 4):
            words = [clean(w) for w in CHECKED[i:i + 4]]
            drawings = [draw_word(profile.hand, w, seed) for w in words]
            for certainty in read_back(profile.hand, reader, words, drawings):
                lost += sum(c <= LOST for c in certainty)
                total += len(certainty)
    return lost / total


if __name__ == "__main__":
    reader, sheets = Reader(), []
    for writer in [int(a) for a in sys.argv[2:] if a.isdigit()]:
        target = likeness.hinge_features([load(writer, 2)[0]])
        for numbers in ((4,),) if ONE_PAGE_ONLY else ((4,), (1, 4)):
            pages = [load(writer, n) for n in numbers]
            start = time.time()
            profile = imitation.learn([p for p, _ in pages], [" ".join(t) for _, t in pages], lambda done: None)
            setup = time.time() - start
            drawn, _ = write_page(profile, TEXT, 2000)
            held_out, _ = write_page(profile, load(writer, 2)[1], 2600)
            words = " ".join(TEXT).split()
            row = (f"{writer} from {len(numbers)} page(s): lost {100 * lost_share(profile, reader):.1f}%, "
                   f"font {100 * font_share(profile, words):.1f}%, setup {setup:.0f} s, "
                   f"distance {likeness.distance(likeness.hinge_features([held_out]), target):.3f}")
            print(row, flush=True)
            sheets.append(label(drawn, row))
    cv2.imwrite(sys.argv[1], np.vstack(sheets))
