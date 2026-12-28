"""Measure how well likeness.py separates real writers.

Three checks, all on real handwriting:
  saqr   many modern writers; first part of a paragraph against the rest of the same page
  pages  the test-set writers; source pages against held-out pages
  damage test-set held-out pages after blur, rescaling or thicker ink, against clean source pages

For each check: AUC (chance that a same-writer pair is closer than a different-writer pair; 0.5 is
guessing), top-1 (the true writer is the nearest of all) and the best single-threshold accuracy.
"""

import csv
import json
from pathlib import Path

import cv2
import numpy as np
from sklearn.metrics import roc_curve, roc_auc_score

from likeness import distance, hinge_features, ink_mask, read_images, writing_components

ROOT = Path(__file__).resolve().parent.parent / "testdata"
SAQR = ROOT / "_downloads/saqr/x/SAQR_Dataset"
FIRST_LOOSE_PAIR = 1168  # from here on SAQR mixes single lines, so one id is not one page
MINIMUM_COMPONENTS = 8  # crops with fewer are empty form lines


def compare(first, second):
    """Score every writer in `first` against every writer in `second`."""
    writers = sorted(set(first) & set(second))
    distances = np.array([[distance(first[a], second[b]) for b in writers] for a in writers])
    same = np.eye(len(writers), dtype=bool)
    labels = same.ravel()
    scores = -distances.ravel()
    false_rate, true_rate, thresholds = roc_curve(labels, scores)
    # Balanced accuracy: different-writer pairs far outnumber same-writer pairs.
    balanced = (true_rate + 1 - false_rate) / 2
    best = balanced.argmax()
    return {
        "writers": len(writers),
        "auc": round(float(roc_auc_score(labels, scores)), 3),
        "top1": round(float(np.mean(distances.argmin(axis=1) == np.arange(len(writers)))), 3),
        "pair_accuracy": round(float(balanced[best]), 3),
        "threshold": round(float(-thresholds[best]), 3),
        "same_median": round(float(np.median(distances[same])), 3),
        "different_median": round(float(np.median(distances[~same])), 3),
    }


def saqr_writers():
    """Return {writer: line pictures} for SAQR pages with at least four written lines."""
    writers = {}
    with open(SAQR / "manifest.csv", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if int(row["pair_id"]) >= FIRST_LOOSE_PAIR:
                continue
            image = cv2.imread(str(SAQR / row["hw_path"]))
            if len(writing_components(ink_mask(image))[1]) >= MINIMUM_COMPONENTS:
                writers.setdefault((row["student_id"], row["category"]), []).append(image)
    return {writer: lines for writer, lines in writers.items() if len(lines) >= 4}


def saqr_check():
    """Compare the first lines of each SAQR page with its last two lines, as in the test set."""
    first, second = {}, {}
    for writer, lines in saqr_writers().items():
        try:
            first[writer], second[writer] = hinge_features(lines[:-2]), hinge_features(lines[-2:])
        except ValueError:
            continue  # the last lines hold too little writing
    return compare(first, second)


def test_set_pages(split):
    """Return {writer: pictures} of one split."""
    pages = {}
    with open(ROOT / "handwriting/manifest.jsonl", encoding="utf-8") as file:
        for row in map(json.loads, file):
            if row["split"] == split:
                pages.setdefault(row["writer"], []).append(ROOT / row["file"])
    return {writer: read_images(paths) for writer, paths in pages.items()}


DAMAGE = {
    "blur": lambda image: cv2.GaussianBlur(image, (0, 0), 1.5),
    "half size": lambda image: cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA),
    "thicker ink": lambda image: cv2.erode(image, np.ones((3, 3), np.uint8)),
}


def main():
    """Run all checks and print one JSON line per result."""
    cv2.setNumThreads(4)
    print("saqr", json.dumps(saqr_check()), flush=True)
    source = {writer: hinge_features(images) for writer, images in test_set_pages("source").items()}
    heldout_images = test_set_pages("heldout")
    heldout = {writer: hinge_features(images) for writer, images in heldout_images.items()}
    print("pages", json.dumps(compare(heldout, source)), flush=True)
    for kind in ("modern", "archive"):
        chosen = {writer: features for writer, features in source.items() if writer.startswith(kind)}
        print(f"pages, {kind} only", json.dumps(compare(heldout, chosen)), flush=True)
    for name, damage in DAMAGE.items():
        damaged = {writer: hinge_features([damage(image) for image in images])
                   for writer, images in heldout_images.items()}
        print(f"damage, {name}", json.dumps(compare(damaged, source)), flush=True)


if __name__ == "__main__":
    main()
