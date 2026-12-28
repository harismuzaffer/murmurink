"""Handwriting likeness: is a piece of writing closer to its target writer than to other writers?

Method: contour-hinge features (Bulacu and Schomaker, 2007), a standard writer-identification
measure that needs no training. We walk along the ink outline and record, at every point, the
angles of the two outline legs that meet there. The histogram of those angle pairs describes slant,
curvature and stroke endings, and depends little on which words were written.

Pictures are reduced to black ink, ruled lines are removed and writing is scaled to one common size,
so paper colour, pen colour and scan resolution do not decide the answer.

The score is a RANKING among writers, not a percentage of similarity. Measured accuracy and its
limits are in docs/TESTING.md.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

COMPONENT_HEIGHT = 40  # letters are scaled so that a typical connected piece is this tall
ANGLE_BINS = 24
LEG_LENGTHS = (5, 10)  # outline steps; short legs see pen detail, long legs see letter shape
MINIMUM_CONTOUR_POINTS = 3000  # below this the histogram is mostly noise


def ink_mask(image):
    """Return a boolean ink mask from a BGR or grey picture, without shading or ruled lines."""
    grey = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    # Dividing by the local paper brightness removes shadows and yellowed paper.
    size = max(31, min(grey.shape) // 20 | 1)
    paper = cv2.medianBlur(cv2.dilate(grey, np.ones((7, 7), np.uint8)), min(size, 101))
    flat = cv2.divide(grey, paper, scale=255)
    _, ink = cv2.threshold(flat, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    for shape in ((ink.shape[1] // 8, 1), (1, ink.shape[0] // 4 + 40)):
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, shape)
        lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel)
        ink = cv2.subtract(ink, cv2.dilate(lines, np.ones((3, 3), np.uint8)))
    return ink > 0


def writing_components(mask):
    """Return bounding boxes and label image of connected pieces that can be letters.

    Specks and dots carry no writer shape. Pieces touching the picture edge or spanning
    much of it are page borders, tables or photo content.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    height, width = mask.shape
    heights = stats[1:, cv2.CC_STAT_HEIGHT]
    areas = stats[1:, cv2.CC_STAT_AREA]
    if not len(heights):
        return [], labels, 0
    # Weighting by ink ignores the many tiny specks when finding the typical size.
    order = np.argsort(heights)
    middle = np.searchsorted(np.cumsum(areas[order]), areas.sum() / 2)
    typical = heights[order][middle]
    kept = []
    for label in range(1, count):
        x, y, w, h, _ = stats[label]
        touches_edge = x == 0 or y == 0 or x + w == width or y + h == height
        if 0.35 * typical <= h <= 3 * typical and w < width / 2 and not touches_edge:
            kept.append(label)
    return [(label, *stats[label][:4]) for label in kept], labels, typical


def hinge_features(images):
    """Return the hinge histogram of all writing in a list of pictures, or raise ValueError."""
    histograms = [np.zeros((2 * ANGLE_BINS, 2 * ANGLE_BINS)) for _ in LEG_LENGTHS]
    points_used = 0
    for image in images:
        boxes, labels, typical = writing_components(ink_mask(image))
        for label, x, y, w, h in boxes:
            piece = (labels[y:y + h, x:x + w] == label).astype(np.uint8) * 255
            scale = COMPONENT_HEIGHT / typical
            interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
            piece = cv2.resize(cv2.copyMakeBorder(piece, 3, 3, 3, 3, cv2.BORDER_CONSTANT), None,
                               fx=scale, fy=scale, interpolation=interpolation)
            contours, _ = cv2.findContours((piece > 127).astype(np.uint8), cv2.RETR_LIST,
                                           cv2.CHAIN_APPROX_NONE)
            for contour in contours:
                points = contour[:, 0, :].astype(float)
                if len(points) < 3 * max(LEG_LENGTHS):
                    continue
                points_used += len(points)
                for histogram, leg in zip(histograms, LEG_LENGTHS):
                    ahead = np.roll(points, -leg, axis=0) - points
                    behind = np.roll(points, leg, axis=0) - points
                    first, second = (
                        (np.arctan2(side[:, 1], side[:, 0]) / (2 * np.pi) % 1 * 2 * ANGLE_BINS).astype(int)
                        % (2 * ANGLE_BINS) for side in (ahead, behind))
                    np.add.at(histogram, (first, second), 1)
    if points_used < MINIMUM_CONTOUR_POINTS:
        raise ValueError(f"Too little handwriting to judge ({points_used} outline points).")
    return np.concatenate([histogram.ravel() / histogram.sum() for histogram in histograms])


def distance(first, second):
    """Chi-squared distance between two feature vectors; 0 means identical."""
    total = first + second
    used = total > 0
    return float(np.sum((first[used] - second[used]) ** 2 / total[used]))


def judge(candidate, target, others):
    """Compare candidate features with the target writer and with other writers.

    Returns the target's rank (1 is best) and the margin: how much nearer the target is than the
    nearest other writer, as a share of that distance. A positive margin means the target won.
    """
    to_target = distance(candidate, target)
    to_others = [distance(candidate, other) for other in others]
    nearest = min(to_others)
    return {
        "distance": to_target,
        "rank": 1 + sum(other < to_target for other in to_others),
        "writers": 1 + len(others),
        "margin": (nearest - to_target) / nearest,
    }


def read_images(paths):
    """Load pictures, failing loudly on unreadable files."""
    images = []
    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Not a readable picture: {path}")
        images.append(image)
    return images


def reference_features(manifest_path, split="source"):
    """Return {writer: features} from the pages of one split in the handwriting manifest."""
    root = Path(manifest_path).resolve().parent.parent
    pages = {}
    with open(manifest_path, encoding="utf-8") as file:
        for row in map(json.loads, file):
            if row["split"] == split:
                pages.setdefault(row["writer"], []).append(root / row["file"])
    return {writer: hinge_features(read_images(paths)) for writer, paths in pages.items()}


def main():
    """Rank writers for generated pictures that claim to imitate --writer."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--manifest", required=True, help="testdata/handwriting/manifest.jsonl")
    parser.add_argument("--writer", required=True, help="target writer id from the manifest")
    parser.add_argument("images", nargs="+", help="generated pictures, judged together")
    arguments = parser.parse_args()
    # Held-out pages are used, so copying the source page cannot win by itself.
    references = reference_features(arguments.manifest, "heldout")
    if arguments.writer not in references:
        parser.error(f"unknown writer; choose from {', '.join(sorted(references))}")
    target = references.pop(arguments.writer)
    candidate = hinge_features(read_images(arguments.images))
    print(json.dumps(judge(candidate, target, list(references.values())), indent=2))


if __name__ == "__main__":
    main()
