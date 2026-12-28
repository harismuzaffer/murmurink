"""Draw the extraction result on top of the page lines, for checking by eye."""
import sys
import time

import cv2
import numpy as np

from demo import FONT
from extract import extract_page
from fallback import BaseFont
from khatt_data import load
from recogniser import SmallHTR

COLOURS = [(200, 60, 0), (0, 130, 0), (0, 0, 220), (180, 0, 180), (0, 140, 200)]


def draw(line):
    canvas = cv2.cvtColor((255 - line.ink * 90).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    for x, y in enumerate(line.baseline):
        canvas[int(y), x] = (160, 160, 0)
    for number, group in enumerate(line.groups):
        if not group.ok:
            continue
        mask = np.isin(line.labels, group.labels)
        for k, piece in enumerate(group.pieces):
            part = mask.copy()
            part[:, :piece.cut_left] = False
            part[:, piece.cut_right:] = False
            part |= np.isin(line.labels, piece.marks)
            canvas[part] = COLOURS[(number + k) % 5]
    return canvas


if __name__ == "__main__":
    reader = SmallHTR()
    writer, paragraph, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    image, text = load(writer, paragraph)
    start = time.time()
    lines, stroke = extract_page(image, text, reader, BaseFont(FONT))
    print(image.shape, "stroke", stroke, "seconds", round(time.time() - start, 2))
    rows = []
    for line in lines:
        ok = sum(g.ok for g in line.groups)
        print(round(line.score, 3), round(line.pitch, 1), f"{ok}/{len(line.groups)}", line.text, "||", reader.read(line.ink))
        rows.append(draw(line))
    width = max(r.shape[1] for r in rows)
    rows = [cv2.copyMakeBorder(r, 4, 4, 0, width - r.shape[1], cv2.BORDER_CONSTANT, value=(255,) * 3) for r in rows]
    cv2.imwrite(out, np.vstack(rows))
