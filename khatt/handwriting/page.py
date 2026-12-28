"""From a photo or scan of a page to one clean ink picture per written line."""
from dataclasses import dataclass

import cv2
import numpy as np

LONG_SIDE = 2800  # larger pictures are shrunk: more pixels cost time and add nothing
SOLID = 0.5  # ink level that is certainly inside a stroke
PALE = 0.3  # ink level of the soft edge of a stroke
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
    stroke = erase_ruled_lines(ink, stroke)
    for unwanted in (crossed_out, specks_and_folds):
        ink[unwanted(ink > SOLID, stroke)] = 0
    if (ink > SOLID).mean() < 0.0005:
        return None  # nothing but rules or dirt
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


def erase_ruled_lines(ink: np.ndarray, stroke: float) -> float:
    """Take printed lines, margins and frames off the page, but leave the writing that crosses them.

    `stroke` is the typical width of all lines on the page, printed or written. Returns the width of
    the pen alone, which decides how much of a letter on a rule must stay.
    """
    width = ink.shape[1]
    trial = ink.copy()
    rules, pen = erase_both_ways(trial, stroke, stroke), stroke
    if rules.any():
        pen = max(stroke, stroke_width(trial > SOLID))
        rules = erase_both_ways(ink, stroke, pen)
        near = cv2.dilate(rules.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        ink[near] = cv2.medianBlur(ink, 3)[near]  # rounds off the notches that are left on the letters
    _, labels, stats, _ = cv2.connectedComponentsWithStats((ink > PALE).astype(np.uint8), connectivity=8)
    _, _, wide, high, area = stats.T
    crumbs = np.bincount(labels[rules > 0], minlength=len(stats)) > 0.9 * area
    # Where two rules cross, each looks like a stroke that crosses the other.
    crossing = np.isin(np.arange(len(stats)), labels[rules == 2]) & (np.maximum(wide, high) < 4 * stroke)
    # What is still so tall is the edge of the sheet or of the pages below it.
    unwanted = crumbs | crossing | (high > max(ink.shape) // 4) & (wide < width // 8)
    unwanted[0] = False
    ink[unwanted[labels]] = 0
    return pen


def erase_both_ways(ink: np.ndarray, stroke: float, pen: float) -> np.ndarray:
    """Erase level and upright rules. Returns how many of them ran through each pixel."""
    height, width = ink.shape
    # The height counts too: on a narrow strip turned sideways, an alif is long compared with the width.
    straight = max(width // 8, height // 12)
    level = erase_rules(ink, straight, straight, stroke, pen)
    # Tall letters stand above each other, so an upright line must be longer to be a margin.
    upright = erase_rules(ink.T, straight, max(height, width) // 4, stroke, pen).T
    return level.astype(np.uint8) + upright


def erase_rules(ink: np.ndarray, straight: int, shortest: int, stroke: float, pen: float) -> np.ndarray:
    """Follow each rule across the page and erase it. Returns where the rules were.

    Rules on a photo slope and curve, so only a `straight` stretch of each is looked for at first. A line
    with less than `shortest` columns to be seen is no rule, nor is one that is mostly gaps and writing.
    """
    solid = (ink > SOLID).astype(np.uint8)
    thick = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((int(1.5 * stroke) + 2, 1), np.uint8))
    # Letters and other rules interrupt a rule.
    thin = cv2.morphologyEx(solid & ~thick, cv2.MORPH_CLOSE, np.ones((1, int(3 * stroke) | 1), np.uint8))
    stretches = straight_stretches(thin, straight)
    count, labels, stats, centres = cv2.connectedComponentsWithStats(stretches, connectivity=8)
    done = np.zeros(ink.shape, bool)
    for label in sorted(range(1, count), key=lambda c: -stats[c, 2]):
        column = int(centres[label][0])
        # The two lines of a double rule can hang together.
        hit = np.flatnonzero(labels[:, column] == label)
        for run in np.split(hit, np.flatnonzero(np.diff(hit) > 1) + 1):
            row = float(run.mean())
            if done[int(row), column]:
                continue  # another stretch of a rule that was already followed
            start, rows, seen = follow_rule(ink, row, column, stroke)
            if seen < max(shortest, 0.4 * len(rows)):
                continue
            for offset in range(-3, 4):
                near = np.clip(np.round(rows).astype(int) + offset, 0, len(ink) - 1)
                done[near, np.arange(start, start + len(rows))] = True
            erase_rule(ink, start, rows, pen)
    return done


def straight_stretches(thin: np.ndarray, length: int) -> np.ndarray:
    """Mark straight pieces of at least this length that slope up to 10 degrees."""
    height, width = thin.shape
    # One pixel of tolerance on each side, for the bend of a rule within one piece.
    thin = cv2.dilate(thin, np.ones((3, 1), np.uint8))
    found = np.zeros_like(thin)
    for slope in np.arange(-0.18, 0.181, 0.015):
        # Sliding the columns makes lines of this slope level, and level lines are quick to find.
        level = np.float32([[1, 0, 0], [-slope, 1, slope * width / 2]])
        back = np.float32([[1, 0, 0], [slope, 1, -slope * width / 2]])
        slid = cv2.warpAffine(thin, level, (width, height), flags=cv2.INTER_NEAREST)
        slid = cv2.morphologyEx(slid, cv2.MORPH_OPEN, np.ones((1, length), np.uint8))
        found |= cv2.warpAffine(slid, back, (width, height), flags=cv2.INTER_NEAREST)
    return found


def follow_rule(ink: np.ndarray, row: float, column: int, stroke: float) -> tuple[int, np.ndarray, int]:
    """First column of a rule, its row in each column from there, and in how many columns it is seen."""
    right, seen_right = follow(ink[:, column:], row, stroke)
    left, seen_left = follow(ink[:, column::-1], row, stroke)
    return column - len(left) + 1, np.concatenate([left[::-1], right[1:]]), seen_right + seen_left


def follow(ink: np.ndarray, row: float, stroke: float) -> tuple[np.ndarray, int]:
    """Follow a rule from the first column on until it ends, straight on where writing covers it."""
    height, width = ink.shape
    reach = int(stroke) + 1
    offsets = np.arange(-reach, reach + 1)
    rows, slope, usual, seen, missing = [], 0.0, None, 0, 0
    for x in range(width):
        if not reach < row < height - reach - 1:
            break
        rows.append(row)
        middle = int(row + 0.5)
        around = ink[middle - reach:middle + reach + 1, x]
        amount = float(around.sum())
        missing = missing + 1 if amount < 0.3 else 0
        if missing > 12 * stroke:
            break
        # Only ink that is no thicker than the rule shows where the rule is.
        if amount >= 0.3 and (usual is None or amount < 1.4 * usual):
            usual = amount if usual is None else 0.95 * usual + 0.05 * amount
            error = float((around * offsets).sum()) / amount + middle - row
            row += 0.15 * error
            slope = float(np.clip(slope + 0.003 * error, -0.25, 0.25))
            seen += 1
        row += slope
    return np.array(rows[:len(rows) - missing] or rows[:1]), seen


def erase_rule(ink: np.ndarray, start: int, rows: np.ndarray, pen: float) -> None:
    """Erase a rule, but not the strokes that cross it or stand on it."""
    height, reach = len(ink), int(1.5 * pen) + 2
    columns = np.arange(start, start + len(rows))
    offsets = np.arange(-reach, reach + 1)[:, None]
    at = np.round(rows).astype(int)[None] + offsets
    inside = (at >= 0) & (at < height)
    band = ink[np.clip(at, 0, height - 1), columns] * inside
    # In each column, only the ink that is connected with the rule: from `top` to `bottom`.
    empty = band < PALE
    top = np.where(empty[:reach + 1], offsets[:reach + 1], -reach - 1).max(0)
    bottom = np.where(empty[reach:], offsets[reach:], reach + 1).min(0)
    amount = (band * (offsets >= top) * (offsets <= bottom)).sum(0)
    rule = rule_thickness(amount)
    alone = amount < 1.15 * rule + 0.2
    # A stroke that stands on the rule or hangs from it keeps the width of the pen, and loses the rest.
    edge = rule / 2 + 1.5
    spare = np.clip(np.round(amount - pen), 0, np.ceil(rule))
    standing = (bottom <= edge) & (top < -edge)
    hanging = (top >= -edge) & (bottom > edge)
    first = np.where(alone, top, np.where(standing, bottom - spare, np.where(hanging, top, 1)))
    last = np.where(alone, bottom, np.where(standing, bottom, np.where(hanging, top + spare, 0)))
    places, hit = np.nonzero((offsets >= first) & (offsets <= last) & inside)
    ink[at[places, hit], columns[hit]] = 0


def rule_thickness(amount: np.ndarray) -> np.ndarray:
    """Ink of the rule alone in each column, from the ink of rule and writing together."""
    seen = np.where(amount > 0.3, amount, np.nan)
    if np.isnan(seen).all():
        return np.zeros(len(amount))
    # Measured in short parts, because a photo is sharper in some places. Some columns of each part hold
    # nothing but the rule, even under a full line of writing, and these have the least ink.
    parts, local = np.array_split(np.arange(len(amount)), max(1, len(amount) // 200)), []
    whole = np.nanpercentile(seen, 15)
    for part in parts:
        some = seen[part][np.isfinite(seen[part])]
        least = min(np.percentile(some, 15), 1.5 * whole) if len(some) else whole
        some = some[some < 1.35 * least]
        local.append(np.median(some) if len(some) else least)
    return np.interp(np.arange(len(amount)), [part.mean() for part in parts], local)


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
    # A copy, because a slice would keep the whole page in memory for every line.
    return ink[max(0, ys.min() - margin):ys.max() + margin + 1,
               max(0, xs.min() - margin):xs.max() + margin + 1].copy()


def smooth(values: np.ndarray, sigma: float) -> np.ndarray:
    size = int(4 * sigma + 0.5) * 2 + 1
    return cv2.GaussianBlur(values.astype(np.float64)[None], (size, 1), sigma, borderType=cv2.BORDER_CONSTANT)[0]
