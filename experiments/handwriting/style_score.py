"""Writer identification features: a stand-in for "does this look like the same hand?".

Contour-hinge (Bulacu & Schomaker) plus white and black run lengths. No training is involved,
so the score cannot have been tuned to our output.
"""
import cv2
import numpy as np

LEG = 9
BINS = 24


def features(ink, pitch):
    """`pitch` is pixels per character; resizing to a fixed pitch hides the scan resolution."""
    k = 24 / pitch
    ink = cv2.resize(ink.astype(np.float32), None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    solid = (ink > 0.5).astype(np.uint8)
    contours, _ = cv2.findContours(solid, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    hinge = np.zeros((2 * BINS, 2 * BINS))
    for contour in contours:
        p = contour[:, 0, :].astype(float)
        if len(p) < 3 * LEG:
            continue
        a = np.roll(p, -LEG, 0) - p
        b = np.roll(p, LEG, 0) - p
        i = (np.arctan2(a[:, 1], a[:, 0]) + np.pi) / (2 * np.pi) * 2 * BINS
        j = (np.arctan2(b[:, 1], b[:, 0]) + np.pi) / (2 * np.pi) * 2 * BINS
        np.add.at(hinge, (i.astype(int) % (2 * BINS), j.astype(int) % (2 * BINS)), 1)
    return [normal(hinge.ravel()), run_lengths(solid, 1), run_lengths(solid.T, 1), run_lengths(solid, 0)]


def run_lengths(solid, value, limit=60):
    row = np.pad((solid == value).astype(np.int8), ((0, 0), (1, 1))).ravel()
    change = np.flatnonzero(np.diff(row))
    lengths = change[1::2] - change[::2]
    return normal(np.bincount(lengths[lengths < limit], minlength=limit).astype(float))


def normal(h):
    return h / max(h.sum(), 1)


def distance(a, b):
    """Chi-square distance, hinge weighted highest."""
    total = 0
    for weight, x, y in zip((2.0, 1.0, 1.0, 0.5), a, b):
        total += weight * float(((x - y) ** 2 / (x + y + 1e-9)).sum())
    return total
