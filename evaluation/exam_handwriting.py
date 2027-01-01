"""The handwriting exam: learn from source pages, write the held-out text, and judge the result.

Run from the project folder, with the app's own Python environment:
  uv run python evaluation/exam_handwriting.py draw [WRITER ...]   learn and draw; about 100 s per writer
  uv run python evaluation/exam_handwriting.py likeness            rank the drawn pages among the 15 writers
  uv run python evaluation/exam_handwriting.py read [WRITER ...]   legibility of the drawn modern lines
  uv run python evaluation/exam_handwriting.py bad                 the 16 bad inputs
Everything lands in testdata/handwriting/exam/. Limits are in docs/TESTING.md.

The held-out pages are used only as the judge's reference, never given to the learning step.
"""

import io
import json
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

PROJECT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PROJECT), str(PROJECT / "evaluation")]

from handwriting_sources import MODERN, MODERN_SOURCE_LINES
from likeness import hinge_features, judge, read_images, reference_features
from text_metrics import score

TESTDATA = PROJECT / "testdata"
MANIFEST = TESTDATA / "handwriting/manifest.jsonl"
EXAM = TESTDATA / "handwriting/exam"
PAPER = 252
SPACE = 0.28  # between words, as a share of the line distance, like the web page
LINE_WIDTH = 1600  # what legibility.py expects


def manifest():
    """Return the rows of the handwriting manifest."""
    return [json.loads(line) for line in MANIFEST.read_text(encoding="utf-8").splitlines()]


def learn(rows, method):
    """Learn from manifest rows the way the app does: upload checks first, then the method."""
    from murmurink.server.uploads import check_text, decode_page

    pages = [decode_page((TESTDATA / row["file"]).read_bytes(), number) for number, row in enumerate(rows, 1)]
    texts = [check_text(row["transcript"], number) for number, row in enumerate(rows, 1)]
    return method.learn(pages, texts, lambda done: None)


def draw_rows(profile, words, width):
    """Place words from the right on as many rows as they need. Returns grey rows and ms per word."""
    pitch = profile.line_height
    rows, times, uses = [], [], {}
    x = -1.0  # no room yet, so the first word opens a row
    for word in words:
        seed = uses[word] = uses.get(word, -1) + 1  # repeated words vary, as in the app
        started = time.perf_counter()
        ink = profile.draw_word(word, seed)
        times.append(1000 * (time.perf_counter() - started))
        if not rows or x - ink.width < 0:
            rows.append(np.full((int(3 * pitch), width), PAPER, np.uint8))
            x = width - 0.3 * pitch
        picture = np.asarray(Image.open(io.BytesIO(ink.png)).convert("RGBA")).astype(float)
        left, top = max(0, int(x - ink.width)), max(0, int(1.6 * pitch - ink.baseline))
        spot = rows[-1][top:top + picture.shape[0], left:left + picture.shape[1]]
        picture = picture[:spot.shape[0], :spot.shape[1]]
        opacity = picture[:, :, 3] / 255
        drawn = PAPER * (1 - opacity) + picture[:, :, 0] * opacity
        np.minimum(spot, drawn.astype(np.uint8), out=spot)  # neighbours may overlap
        x -= ink.advance + SPACE * pitch
    return rows, times


def as_page(rows, pitch):
    """Overlap tall rows at the writer's line distance."""
    page = np.full((int(pitch * (len(rows) + 2)), rows[0].shape[1]), PAPER, np.uint8)
    for number, row in enumerate(rows):
        spot = page[int(number * pitch):int(number * pitch) + row.shape[0]]
        np.minimum(spot, row[:spot.shape[0]], out=spot)
    return page


def draw_line(profile, text):
    """Draw one text line in one picture of LINE_WIDTH, however long it is."""
    rows, times = draw_rows(profile, text.split(), width=int(len(text) * profile.line_height) + 400)
    if len(rows) != 1:
        raise ValueError(f"The line did not fit on one row: {text}")
    row = rows[0]
    columns = np.flatnonzero(row.min(axis=0) < 200)
    lines = np.flatnonzero(row.min(axis=1) < 200)
    line = row[max(0, lines[0] - 20):lines[-1] + 20, max(0, columns[0] - 60):columns[-1] + 60]
    scale = LINE_WIDTH / line.shape[1]
    method = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    return cv2.resize(line, None, fx=scale, fy=scale, interpolation=method), times


def draw(writers):
    """Learn each writer and draw the held-out text; for modern writers also all seven lines."""
    from murmurink.handwriting import imitation

    rows = manifest()
    for writer in writers:
        folder = EXAM / writer
        folder.mkdir(parents=True, exist_ok=True)
        started = time.monotonic()
        try:
            profile = learn([r for r in rows if r.get("writer") == writer and r["split"] == "source"], imitation)
        except Exception as error:  # the exam must go on, and the failure is itself a result
            (folder / "result.json").write_text(json.dumps({"failed": repr(error)}), encoding="utf-8")
            print(writer, "FAILED", repr(error), flush=True)
            continue
        seconds = time.monotonic() - started
        words = [w for r in rows if r.get("writer") == writer and r["split"] == "heldout"
                 for w in r["transcript"].split()]
        drawn, times = draw_rows(profile, words, width=int(14 * profile.line_height))
        cv2.imwrite(str(folder / "heldout.png"), as_page(drawn, profile.line_height))
        for number, text in MODERN[writer][2].items() if writer in MODERN else ():
            line, line_times = draw_line(profile, text)
            times += line_times
            cv2.imwrite(str(folder / f"line_{number}.png"), line)
        result = {"learn_seconds": round(seconds, 1), "word_ms_median": round(statistics.median(times), 1),
                  "word_ms_p95": round(float(np.percentile(times, 95)), 1)}
        (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
        print(writer, json.dumps(result), flush=True)


def likeness():
    """Judge every drawn page against the held-out pages of all writers."""
    references = reference_features(MANIFEST, "heldout")
    for writer in sorted(references):
        path = EXAM / writer / "heldout.png"
        if not path.exists():
            print(writer, "not drawn")
            continue
        others = [features for name, features in references.items() if name != writer]
        print(writer, json.dumps(judge(hinge_features(read_images([path])), references[writer], others)))


def read(writers):
    """Read the drawn lines, and report the held-out ones separately."""
    from legibility import read_text, reader

    everything, heldout = [], []
    with reader(), open(EXAM / "readings.jsonl", "w", encoding="utf-8") as log:
        for writer in writers:
            for index, (number, text) in enumerate(sorted(MODERN[writer][2].items())):
                path = EXAM / writer / f"line_{number}.png"
                if not path.exists():
                    print(writer, number, "not drawn")
                    continue
                pair = (text, read_text(cv2.imread(str(path))))
                everything.append(pair)
                if index >= MODERN_SOURCE_LINES:
                    heldout.append(pair)
                log.write(json.dumps({"writer": writer, "pair": number, "reference": pair[0],
                                      "hypothesis": pair[1]}, ensure_ascii=False) + "\n")
                log.flush()
    print("all lines", json.dumps(score(everything, lenient=True)))
    print("held-out lines", json.dumps(score(heldout, lenient=True)))


def bad():
    """Give every bad input to the app's own checks and compare with what the manifest expects."""
    from murmurink.handwriting import PageProblem, imitation
    from murmurink.server.problems import Problem

    rows = manifest()
    # A user must type a text with every page; pages without one get the text of a normal page.
    usual = next(row["transcript"] for row in rows if row["id"] == "modern_2/source_1")
    for row in (row for row in rows if row["split"] == "bad"):
        try:
            learn([{**row, "transcript": row["transcript"] or usual}], imitation)
            outcome = "accepted"
        except (Problem, PageProblem) as problem:
            outcome = f"refused: {problem.code}"
        except Exception as error:  # anything else would reach the user as a crash
            outcome = f"CRASH {error!r}"
        print(f"{row['id']:26} {outcome:32} expected: {row['expected']}", flush=True)


def main():
    """Pick the step from the command line."""
    step, chosen = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if step == "draw":
        draw(chosen or sorted({row["writer"] for row in manifest() if row["split"] == "source"}))
    elif step == "likeness":
        likeness()
    elif step == "read":
        read(chosen or sorted(MODERN))
    elif step == "bad":
        bad()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
