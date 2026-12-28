"""Let R3's separate reader (Nuqta, a vision-language model) read real and generated lines.

It took no part in cutting or checking letters, so it is a fairer judge than our own recogniser.
usage: independent_reader.py LINES_PER_WRITER WRITER [WRITER ...]
"""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.append(str(Path(__file__).resolve().parents[2] / "evaluation"))
import legibility
from text_metrics import score

from demo import build_hand
from evaluate import draw_text_lines, real_lines
from recogniser import SmallHTR

legibility.THREADS = 2
per_writer, writers = int(sys.argv[1]), [int(w) for w in sys.argv[2:]]
ours = SmallHTR()
rows = []
for writer in writers:
    hand = build_hand(writer, [1, 4], ours, "full", True)
    lines, text = real_lines(writer, 2)
    for line in text[:per_writer]:
        hand.check_text(ours, line)
    drawn = draw_text_lines(hand, text)
    for k in range(min(per_writer, len(text))):
        rows += [(writer, "real", text[k], lines[k]), (writer, "generated", text[k], drawn[k])]


def picture(ink):
    ink = np.pad(ink, 20)
    grey = np.clip(250 - 220 * ink, 0, 255).astype(np.uint8)
    return cv2.cvtColor(cv2.resize(grey, None, fx=1600 / grey.shape[1], fy=1600 / grey.shape[1],
                                   interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)


pairs = {"real": [], "generated": []}
with legibility.reader():
    for writer, kind, wanted, ink in rows:
        got = legibility.read_text(picture(ink))
        pairs[kind].append((writer, wanted, got))
        print(writer, kind, "|", wanted, "|", got, flush=True)
for kind, values in pairs.items():
    for writer in writers:
        print(writer, kind, "CER", round(100 * score([v[1:] for v in values if v[0] == writer], True)["cer"], 1))
    print(kind, score([v[1:] for v in values], True))
