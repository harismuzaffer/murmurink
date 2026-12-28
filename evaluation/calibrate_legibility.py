"""Measure the legibility reader on real handwriting and check that it reacts to bad writing.

Conditions, all on hand-checked lines from the eight modern test writers:
  real      the lines as scanned (all 56); this is the baseline
  printed   the same sentences in print, two lines per writer; the reader's best case
  no dots   dots removed, two lines per writer; a serious legibility fault in Arabic
  warped    letters bent out of shape, two lines per writer
  scrambled ink cut into narrow strips and shuffled in small groups; nobody could read it

Name conditions on the command line to run only those. Each writes its readings to
testdata/handwriting/readings/<condition>.jsonl, so the numbers can be checked later.
"""

import argparse
import json
import signal
import sys
import time

import cv2
import numpy as np

from handwriting_sources import MODERN
from legibility import DOWNLOADS, read_text, reader
from text_metrics import score

SAQR = DOWNLOADS / "saqr/x/SAQR_Dataset"
READINGS = DOWNLOADS.parent / "handwriting/readings"


def remove_dots(image):
    """Erase pieces much smaller than a letter."""
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, ink = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    largest_dot = 0.3 * np.percentile(stats[1:, cv2.CC_STAT_AREA], 75)
    result = image.copy()
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] < largest_dot:
            piece = cv2.dilate((labels == label).astype(np.uint8), np.ones((5, 5), np.uint8))
            result[piece > 0] = 255
    return result


def warp(image):
    """Shift ink by a smooth random field of up to about a third of a letter."""
    generator = np.random.default_rng(1)
    height, width = image.shape[:2]
    shifts = []
    for _ in range(2):
        field = cv2.GaussianBlur(generator.normal(0, 1, (height, width)).astype(np.float32), (0, 0), 9)
        shifts.append(field / np.abs(field).max() * 14)
    rows, columns = np.mgrid[0:height, 0:width].astype(np.float32)
    return cv2.remap(image, columns + shifts[0], rows + shifts[1], cv2.INTER_LINEAR,
                     borderValue=(255, 255, 255))


def scramble(image):
    """Swap neighbouring vertical strips, which destroys letters but keeps the ink."""
    generator = np.random.default_rng(1)
    strips = np.array_split(image, image.shape[1] // 25, axis=1)
    order = np.concatenate([group[generator.permutation(len(group))]
                            for group in np.array_split(np.arange(len(strips)), len(strips) // 6)])
    return np.hstack([strips[index] for index in order])


def lines(per_writer=None):
    """Yield (writer, pair number, text) for the chosen number of lines per writer."""
    for writer, (_, _, texts) in MODERN.items():
        for number in sorted(texts)[:per_writer]:
            yield writer, number, texts[number]


def picture(folder, number):
    """Load one SAQR line picture."""
    image = cv2.imread(str(SAQR / f"{folder}/{number:06}.png"))
    if image is None:
        raise FileNotFoundError(f"SAQR {folder} picture {number} is missing")
    return image


CONDITIONS = {  # name: (SAQR folder, change to the picture, lines per writer)
    "real": ("hw", lambda image: image, None),
    "printed": ("gt", lambda image: image, 2),
    "no_dots": ("hw", remove_dots, 2),
    "warped": ("hw", warp, 2),
    "scrambled": ("hw", scramble, 2),
}


def run_condition(name):
    """Read every line of one condition, log the readings and return the (text, reading) pairs."""
    folder, change, per_writer = CONDITIONS[name]
    READINGS.mkdir(parents=True, exist_ok=True)
    pairs = []
    with open(READINGS / f"{name}.jsonl", "w", encoding="utf-8") as log:
        for writer, number, text in lines(per_writer):
            reading = read_text(change(picture(folder, number)))
            pairs.append((text, reading))
            log.write(json.dumps({"condition": name, "writer": writer, "pair": number,
                                  "reference": text, "hypothesis": reading}, ensure_ascii=False) + "\n")
            log.flush()
    return pairs


def main():
    """Run the chosen conditions and print their error rates."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("conditions", nargs="*", help=f"any of {', '.join(CONDITIONS)}; default all")
    chosen = parser.parse_args().conditions or list(CONDITIONS)
    unknown = set(chosen) - set(CONDITIONS)
    if unknown:
        parser.error(f"unknown condition: {', '.join(sorted(unknown))}")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    with reader():
        for name in chosen:
            started = time.monotonic()
            pairs = run_condition(name)
            seconds = (time.monotonic() - started) / len(pairs)
            print(name, f"{seconds:.1f} s per line", json.dumps(score(pairs, lenient=True)), flush=True)


if __name__ == "__main__":
    main()
