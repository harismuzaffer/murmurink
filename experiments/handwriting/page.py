"""Photo or scan of a page -> clean ink map -> one ink map per text line."""
import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d


def ink_map(gray):
    """Return darkness in 0..1 with paper colour and shadows removed."""
    gray = gray.astype(np.float32)
    # A closing wider than any pen stroke estimates the paper under the ink.
    k = max(15, min(gray.shape) // 20) | 1
    paper = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    paper = cv2.GaussianBlur(paper, (0, 0), k / 2)
    dark = np.clip(1 - gray / np.maximum(paper, 1), 0, 1)
    level, _ = cv2.threshold((dark * 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    level = max(level / 255, 0.12)
    # Map the paper noise to 0 and typical ink to 1, keeping soft stroke edges.
    typical = np.median(dark[dark > level]) if (dark > level).any() else 1.0
    ink = np.clip((dark - 0.45 * level) / (typical - 0.45 * level), 0, 1)
    solid = (ink > 0.5).astype(np.uint8)
    stroke = stroke_width(solid)
    # Ruled lines, frames and scan borders are far longer than any pen stroke.
    for shape in ((ink.shape[1] // 8, 1), (1, ink.shape[0] // 4 + 40)):
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, shape)
        rules = cv2.dilate(cv2.morphologyEx(solid, cv2.MORPH_OPEN, kernel), np.ones((5, 5), np.uint8))
        ink[rules > 0] = 0
        solid[rules > 0] = 0
    scribbles = crossed_out(solid, stroke)
    ink[scribbles] = 0
    solid[scribbles] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    small = stats[:, 4] < max(4, 0.25 * stroke ** 2)
    # A paper fold shows up as a long line much thinner than the pen.
    fold = (stats[:, 2] < 0.6 * stroke) & (stats[:, 3] > 6 * stroke)
    ink[(small | fold)[labels] & (solid > 0)] = 0
    return ink, stroke


def crossed_out(solid, stroke):
    """Mask of scribbled-out words: strokes packed so densely that they form a blob no letter has."""
    def disc(size):
        return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
    filled = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, disc(max(3, int(1.2 * stroke)) | 1))
    blobs = cv2.morphologyEx(filled, cv2.MORPH_OPEN, disc(int(4.5 * stroke) | 1))
    count, labels = cv2.connectedComponents(solid, connectivity=8)
    # Tight loops make small blobs in good words, so the blob must be a large part of the piece.
    area = np.bincount(labels.ravel(), minlength=count)
    blob_area = np.bincount(labels[blobs > 0], minlength=count)
    scribbled = blob_area > 0.45 * area
    scribbled[0] = False
    return scribbled[labels]


def ink_darkness(gray, ink):
    """Grey level of the writer's ink: the median inside the strokes, away from their soft edges."""
    if gray.shape != ink.shape:
        raise ValueError("The picture and its ink map must have the same size.")
    core = cv2.erode((ink > 0.5).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    return float(np.median(gray[core])) if core.any() else 0.0


def stroke_width(solid):
    """Typical pen stroke width in pixels."""
    distance = cv2.distanceTransform(solid.astype(np.uint8), cv2.DIST_L2, 5)
    ridge = (distance >= cv2.dilate(distance, np.ones((3, 3)))) & (solid > 0)
    return float(2 * np.median(distance[ridge])) if ridge.any() else 3.0


def deskew(ink):
    """Rotate so that text rows give the sharpest row profile."""
    h, w = ink.shape
    small = cv2.resize(ink, None, fx=400 / w, fy=400 / w, interpolation=cv2.INTER_AREA)
    best = max(np.arange(-5, 5.1, 0.5), key=lambda a: np.var(np.diff(rotate(small, a).sum(1))))
    return rotate(ink, best) if abs(best) > 0.2 else ink


def rotate(image, angle):
    h, w = image.shape
    return cv2.warpAffine(image, cv2.getRotationMatrix2D((w / 2, h / 2), float(angle), 1), (w, h), flags=cv2.INTER_LINEAR)


def line_centres(ink, count=None):
    """Rows where text lines sit. With a known line count, a small search places them evenly."""
    profile = ink.sum(1)
    rows = np.flatnonzero(profile > 0.02 * profile.max())
    top, bottom = rows[0], rows[-1]
    if count is None:
        count = guess_line_count(profile[top:bottom + 1])
    if count == 1:
        return [int(np.average(np.arange(len(profile)), weights=profile))]
    pitch = (bottom - top) / count
    smooth = gaussian(profile, pitch / 7)
    smooth = smooth / smooth.max()
    # Dynamic programme: maximise ink on the centres, punish uneven spacing.
    h = len(profile)
    score = np.full((count, h), -np.inf)
    back = np.zeros((count, h), int)
    first = np.arange(top, min(h, int(top + 1.3 * pitch)))
    score[0, first] = smooth[first]
    offsets = np.arange(int(0.55 * pitch), int(1.7 * pitch))
    penalty = 1.0 * ((offsets - pitch) / pitch) ** 2
    for i in range(1, count):
        for y in range(top + offsets[0], bottom + 1):
            prev = y - offsets
            ok = prev >= 0
            options = score[i - 1, prev[ok]] - penalty[ok]
            k = int(np.argmax(options))
            score[i, y], back[i, y] = options[k] + smooth[y], prev[ok][k]
    y = int(np.argmax(score[-1]))
    centres = [y]
    for i in range(count - 1, 0, -1):
        y = back[i, y]
        centres.append(int(y))
    return centres[::-1]


def gaussian(values, sigma):
    return gaussian_filter1d(values.astype(float), sigma, mode="constant")


def guess_line_count(profile):
    """Count lines from the strongest repeat distance of the row profile."""
    centred = gaussian(profile, 2) - gaussian(profile, len(profile) / 6)
    corr = np.correlate(centred, centred, "full")[len(centred) - 1:]
    low, high = max(12, len(profile) // 30), max(14, len(profile) // 2)
    peaks = [i for i in range(low, high) if corr[i] >= corr[max(0, i - 5):i + 6].max()]
    if not peaks:
        return 1
    # The plain (not length-corrected) correlation favours one line pitch over its multiples.
    pitch = max(peaks, key=lambda i: corr[i])
    return max(1, int(round(len(profile) / pitch)))


def split_lines(ink, count=None):
    """Return one full-page-size ink map per text line."""
    centres = line_centres(ink, count)
    if len(centres) == 1:
        return [ink]
    seams = [seam_between(ink, a, b) for a, b in zip(centres, centres[1:])]
    rows = np.arange(ink.shape[0])[:, None]
    region = sum((rows > seam[None, :]).astype(np.int32) for seam in seams)
    # A whole stroke belongs to one line even when its tail crosses the seam.
    n, labels = cv2.connectedComponents((ink > 0.3).astype(np.uint8), connectivity=8)
    votes = np.zeros((n, len(centres)))
    np.add.at(votes, (labels.ravel(), region.ravel()), ink.ravel())
    share = votes / np.maximum(votes.sum(1, keepdims=True), 1e-6)
    owner = share.argmax(1)
    whole = share.max(1) > 0.75
    final = np.where(whole[labels] & (labels > 0), owner[labels], region)
    # Soft edge pixels follow the solid stroke they touch.
    return [np.where(final == i, ink, 0) for i in range(len(centres))]


def seam_between(ink, top, bottom):
    """Left-to-right path between two lines that crosses as little ink as possible."""
    band = ink[top:bottom].astype(np.float32)
    h, w = band.shape
    middle = np.abs(np.arange(h) - h / 2) / h
    cost = band * 3 + (0.03 + 0.15 * middle[:, None] ** 2)
    total, back = cost.copy(), np.zeros((h, w), int)
    for x in range(1, w):
        prev = np.pad(total[:, x - 1], 1, constant_values=np.inf)
        options = np.stack([prev[:-2] + 0.02, prev[1:-1], prev[2:] + 0.02])
        back[:, x] = options.argmin(0) - 1
        total[:, x] += options.min(0)
    seam = np.zeros(w, int)
    seam[-1] = total[:, -1].argmin()
    for x in range(w - 1, 0, -1):
        seam[x - 1] = np.clip(seam[x] + back[seam[x], x], 0, h - 1)
    return seam + top


def crop(ink, pad=2):
    """Tight crop; returns the crop and its (top, left) offset."""
    ys, xs = np.nonzero(ink > 0.3)
    if len(ys) == 0:
        return ink[:1, :1], (0, 0)
    t, l = max(0, ys.min() - pad), max(0, xs.min() - pad)
    return ink[t:ys.max() + pad + 1, l:xs.max() + pad + 1], (t, l)
