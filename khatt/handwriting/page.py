"""From a photo or scan of a page to one clean ink picture per written line."""
from dataclasses import dataclass

import cv2
import numpy as np

LONG_SIDE = 2800  # larger pictures are shrunk: more pixels cost time and add nothing
SOLID = 0.5  # ink level that is certainly inside a stroke
TABLE = 0.55  # brightness of the table as a share of the paper beside it, at most
MIN_CONTRAST = 0.12  # writing must be at least this much darker than the paper


@dataclass
class InkPage:
    """A straightened page without its paper."""

    ink: np.ndarray  # 0 for paper, 1 for typical ink
    stroke: float  # pen width in pixels
    darkness: float  # grey level of the ink on white paper, 0 to 255
    line_height: float = 0.0  # distance between lines; known once the lines are found


def read_page(grey: np.ndarray) -> InkPage | None:
    """Remove paper, shadows, ruled lines and crossed-out words. None if the page has no ink."""
    grey = shrink(grey).astype(np.float32)
    # A closing wider than any pen stroke estimates the paper under the ink.
    size = max(15, min(grey.shape) // 20) | 1
    paper = cv2.morphologyEx(grey, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    inside = 1 - surroundings(paper).astype(np.float32)
    # Blurred without the table, whose dark edge would otherwise look like ink.
    weight = np.maximum(cv2.GaussianBlur(inside, (0, 0), size / 2), 1e-3)
    paper = np.maximum(cv2.GaussianBlur(paper * inside, (0, 0), size / 2) / weight, 1)
    dark = np.clip(1 - grey / paper, 0, 1) * inside
    level, _ = cv2.threshold((dark * 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    level = max(level / 255, MIN_CONTRAST)
    if (dark > level).mean() < 0.0005:
        return None
    typical = np.median(dark[dark > level])
    # Paper noise goes to 0 and typical ink to 1; the soft edges of strokes stay soft.
    ink = np.clip((dark - 0.45 * level) / (typical - 0.45 * level), 0, 1).astype(np.float32)
    stroke = stroke_width(ink > SOLID)
    for unwanted in (ruled_lines, crossed_out, specks_and_folds):
        ink[unwanted(ink > SOLID, stroke)] = 0
    inside = cv2.erode((ink > SOLID).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    darkness = 255 * (1 - np.median(dark[inside])) if inside.any() else 255 * (1 - typical)
    return InkPage(straighten(ink), stroke, float(darkness))


def surroundings(paper: np.ndarray) -> np.ndarray:
    """The table or floor around the sheet: areas along the border, far darker than the paper beside them.

    `paper` is the picture without its writing. Shadows on the sheet are not that dark or not that sudden.
    """
    height, width = paper.shape
    scale = 300 / max(height, width)
    small = cv2.resize(paper, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    brightest_near = cv2.dilate(small, np.ones((61, 61), np.uint8))
    dark = touching_border(small < TABLE * brightest_near)
    if not dark.any():
        return np.zeros(paper.shape, bool)
    # What the dark rim cuts off from the sheet is also table.
    _, labels, stats, _ = cv2.connectedComponentsWithStats((~dark).astype(np.uint8), connectivity=4)
    sheet = labels == 1 + stats[1:, 4].argmax()
    outside = cv2.dilate((~sheet).astype(np.uint8), np.ones((5, 5), np.uint8))  # the blurred edge itself
    return cv2.resize(outside, (width, height), interpolation=cv2.INTER_NEAREST) > 0


def touching_border(mask: np.ndarray) -> np.ndarray:
    """Only those areas of a mask that reach the border of the picture."""
    _, labels = cv2.connectedComponents(mask.astype(np.uint8), connectivity=4)
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    return np.isin(labels, border[border > 0])


def shrink(grey: np.ndarray) -> np.ndarray:
    scale = LONG_SIDE / max(grey.shape)
    return grey if scale >= 1 else cv2.resize(grey, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)


def stroke_width(solid: np.ndarray) -> float:
    """Typical pen width in pixels."""
    distance = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_L2, 5)
    ridge = (distance >= cv2.dilate(distance, np.ones((3, 3)))) & solid
    return float(2 * np.median(distance[ridge])) if ridge.any() else 3.0


def ruled_lines(solid: np.ndarray, stroke: float) -> np.ndarray:
    """Printed lines, frames and scan borders: far longer than any pen stroke."""
    height, width = solid.shape
    found = np.zeros((height, width), np.uint8)
    for shape in ((width // 8, 1), (1, height // 4 + 40)):
        long = cv2.getStructuringElement(cv2.MORPH_RECT, shape)
        found |= cv2.morphologyEx(solid.astype(np.uint8), cv2.MORPH_OPEN, long)
    return cv2.dilate(found, np.ones((5, 5), np.uint8)) > 0


def crossed_out(solid: np.ndarray, stroke: float) -> np.ndarray:
    """Scribbled-out words: strokes packed so densely that they form a blob no letter has."""
    solid = solid.astype(np.uint8)
    filled = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, disc(max(3, 1.2 * stroke)))
    blobs = cv2.morphologyEx(filled, cv2.MORPH_OPEN, disc(4.5 * stroke))
    count, labels = cv2.connectedComponents(solid, connectivity=8)
    # Tight loops make small blobs in good words, so the blob must be a large part of the piece.
    scribbled = np.bincount(labels[blobs > 0], minlength=count) > 0.45 * np.bincount(labels.ravel(), minlength=count)
    scribbled[0] = False
    return scribbled[labels]


def specks_and_folds(solid: np.ndarray, stroke: float) -> np.ndarray:
    """Dirt smaller than any dot, and paper folds: long lines much thinner than the pen."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(solid.astype(np.uint8), connectivity=8)
    unwanted = stats[:, 4] < max(4, 0.25 * stroke ** 2)
    unwanted |= (stats[:, 2] < 0.6 * stroke) & (stats[:, 3] > 6 * stroke)
    unwanted[0] = False
    return unwanted[labels]


def disc(size: float) -> np.ndarray:
    size = int(size) | 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def straighten(ink: np.ndarray) -> np.ndarray:
    """Turn the page so that the text rows are level."""
    small = cv2.resize(ink, None, fx=400 / ink.shape[1], fy=400 / ink.shape[1], interpolation=cv2.INTER_AREA)
    angle = max(np.arange(-10, 10.1, 0.5), key=lambda a: np.var(np.diff(turn(small, a).sum(1))))
    return turn(ink, angle) if abs(angle) > 0.2 else ink


def turn(ink: np.ndarray, angle: float) -> np.ndarray:
    height, width = ink.shape
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), float(angle), 1)
    return cv2.warpAffine(ink, matrix, (width, height), flags=cv2.INTER_LINEAR)


# ---------- lines ----------
def guess_line_count(ink: np.ndarray) -> int:
    """Count lines from the strongest repeat distance of the row profile."""
    profile = ink.sum(1)
    rows = np.flatnonzero(profile > 0.02 * profile.max())
    profile = profile[rows[0]:rows[-1] + 1]
    centred = smooth(profile, 2) - smooth(profile, len(profile) / 6)
    match = np.correlate(centred, centred, "full")[len(centred) - 1:]
    low, high = max(12, len(profile) // 30), max(14, len(profile) // 2)
    peaks = [i for i in range(low, min(high, len(match))) if match[i] >= match[max(0, i - 5):i + 6].max()]
    if not peaks:
        return 1
    # Not corrected for length: that favours one line distance over its multiples.
    return max(1, round(len(profile) / max(peaks, key=lambda i: match[i])))


def split_lines(ink: np.ndarray, count: int) -> list[np.ndarray]:
    """One cropped ink picture per written line, top to bottom. Empty lines are left out."""
    centres = line_centres(ink, count)
    if len(centres) == 1:
        return [crop(ink)]
    seams = [seam_between(ink, a, b) for a, b in zip(centres, centres[1:])]
    rows = np.arange(ink.shape[0])[:, None]
    region = sum((rows > seam[None]).astype(np.int32) for seam in seams)
    # A whole stroke belongs to one line, even when its tail crosses the seam.
    n, labels = cv2.connectedComponents((ink > 0.3).astype(np.uint8), connectivity=8)
    votes = np.bincount(labels.ravel() * count + region.ravel(), ink.ravel(), n * count).reshape(n, count)
    share = votes / np.maximum(votes.sum(1, keepdims=True), 1e-6)
    whole = share.max(1) > 0.75
    line_of = np.where(whole[labels] & (labels > 0), share.argmax(1)[labels], region)
    lines = [crop(np.where(line_of == i, ink, 0)) for i in range(count)]
    return [line for line in lines if min(line.shape) >= 10]


def line_centres(ink: np.ndarray, count: int) -> list[int]:
    """Rows of the text lines: as much ink as possible, evenly spaced (dynamic programming)."""
    profile = ink.sum(1)
    rows = np.flatnonzero(profile > 0.02 * profile.max())
    top, bottom = int(rows[0]), int(rows[-1])
    pitch = (bottom - top) / count
    if count == 1 or pitch < 8:
        return [(top + bottom) // 2]
    dense = smooth(profile, pitch / 7)
    dense = dense / dense.max()
    score = np.full((count, len(profile)), -np.inf)
    back = np.zeros((count, len(profile)), int)
    first = np.arange(top, min(len(profile), int(top + 1.3 * pitch)))
    score[0, first] = dense[first]
    offsets = np.arange(int(0.55 * pitch), int(1.7 * pitch))
    unevenness = ((offsets - pitch) / pitch) ** 2
    for i in range(1, count):
        for y in range(top + offsets[0], bottom + 1):
            before = y - offsets
            ok = before >= 0
            options = score[i - 1, before[ok]] - unevenness[ok]
            k = int(np.argmax(options))
            score[i, y], back[i, y] = options[k] + dense[y], before[ok][k]
    centres = [int(np.argmax(score[-1]))]
    for i in range(count - 1, 0, -1):
        centres.append(int(back[i, centres[-1]]))
    return centres[::-1]


def seam_between(ink: np.ndarray, top: int, bottom: int) -> np.ndarray:
    """Path from the left edge to the right between two lines that crosses as little ink as possible."""
    band = ink[top:bottom]
    height, width = band.shape
    from_middle = np.abs(np.arange(height) - height / 2) / height
    total = band * 3 + (0.03 + 0.15 * from_middle[:, None] ** 2)
    back = np.zeros((height, width), int)
    for x in range(1, width):
        before = np.pad(total[:, x - 1], 1, constant_values=np.inf)
        options = np.stack([before[:-2] + 0.02, before[1:-1], before[2:] + 0.02])
        back[:, x] = options.argmin(0) - 1
        total[:, x] += options.min(0)
    seam = np.zeros(width, int)
    seam[-1] = total[:, -1].argmin()
    for x in range(width - 1, 0, -1):
        seam[x - 1] = np.clip(seam[x] + back[seam[x], x], 0, height - 1)
    return seam + top


def crop(ink: np.ndarray, margin: int = 2) -> np.ndarray:
    ys, xs = np.nonzero(ink > 0.3)
    if len(ys) == 0:
        return ink[:1, :1]
    return ink[max(0, ys.min() - margin):ys.max() + margin + 1, max(0, xs.min() - margin):xs.max() + margin + 1]


def smooth(values: np.ndarray, sigma: float) -> np.ndarray:
    size = int(4 * sigma + 0.5) * 2 + 1
    return cv2.GaussianBlur(values.astype(np.float64)[None], (size, 1), sigma, borderType=cv2.BORDER_CONSTANT)[0]
