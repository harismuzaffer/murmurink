"""Side-by-side sheets, live drawing time, and the likeness score from ticket R3.

usage: final_check.py WRITER [WRITER ...]
"""
import importlib.util
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from demo import build_hand, label, line_pitch
from khatt_data import load
from recogniser import SmallHTR

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("likeness", HERE.parents[1] / "evaluation" / "likeness.py")
likeness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(likeness)


def live_times(hand, text, width, pitch):
    """Milliseconds per update when the text grows one word at a time, as it does during speech."""
    hand.word_cache.clear()
    words, times = text.split(), []
    for count in range(1, len(words) + 1):
        start = time.perf_counter()
        hand.draw_lines(" ".join(words[:count]), width, pitch)
        times.append(1000 * (time.perf_counter() - start))
    return times


def to_picture(ink, dark):
    return np.clip(252 - ink * (252 - dark), 0, 255).astype(np.uint8)


writers = [int(w) for w in sys.argv[1:]]
others = {}
for writer in range(1, 1001, 25):
    image, _ = load(writer, 2)
    if image is not None and writer not in writers:
        others[writer] = likeness.hinge_features([image])
print("other writers in gallery", len(others))
reader = SmallHTR()
for writer in writers:
    start = time.time()
    hand = build_hand(writer, [1, 4], reader, "full", True)
    setup = time.time() - start
    page_1, _ = load(writer, 1)
    real, text = load(writer, 2)
    pitch = line_pitch(real, text)
    times = live_times(hand, " ".join(text), real.shape[1], pitch)
    hand.word_cache.clear()
    # What the app would do beside the drawing: read every new word back and repair it.
    start = time.time()
    checks = hand.check_text(reader, " ".join(text))
    check_ms = 1000 * (time.time() - start) / len(checks)
    print(writer, f"word check: {sum(t == 1 for _, t in checks)} of {len(checks)} fine at once, "
          f"{sum(ok and t > 1 for ok, t in checks)} repaired, {sum(not ok for ok, _ in checks)} still doubtful, {check_ms:.0f} ms/word")
    hand.letters_drawn, hand.font_letters = 0, []
    drawn = to_picture(hand.draw_lines(" ".join(text), real.shape[1], pitch), hand.ink_grey)
    missing = f"{len(hand.font_letters)} of {hand.letters_drawn}: " + "".join(l.text for l in hand.font_letters)
    target = likeness.hinge_features([real])
    for name, picture in (("generated", drawn), ("real page 1", page_1)):
        result = likeness.judge(likeness.hinge_features([picture]), target, list(others.values()))
        print(writer, name, {k: round(v, 3) for k, v in result.items()})
    print(writer, f"setup {setup:.0f}s, update median {np.median(times):.1f} p95 {np.percentile(times, 95):.1f} "
          f"max {max(times):.1f} ms, words {len(times)}, font letters: {missing}", flush=True)
    width = max(page_1.shape[1], real.shape[1])
    rows = [label(page_1, "SOURCE PAGE (real, 1 of 2)"), label(real, "HELD-OUT PAGE (real, never shown to the method)"),
            label(drawn, "GENERATED, same words as the held-out page")]
    rows = [cv2.copyMakeBorder(r, 0, 0, 0, width - r.shape[1], cv2.BORDER_CONSTANT, value=252) for r in rows]
    cv2.imwrite(str(HERE / "out" / f"khatt_{writer:04d}.png"), np.vstack(rows))
