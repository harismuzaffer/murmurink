"""From a photo or scan of a page to one clean ink picture per written line."""
from dataclasses import dataclass

import cv2
import numpy as np

LONG_SIDE = 2800  # larger pictures are shrunk: more pixels cost time and add nothing
SOLID = 0.5  # ink level that is certainly inside a stroke
PALE = 0.3  # ink level of the soft edge of a stroke
TABLE = 0.55  # brightness of the table as a share of the paper beside it, at most
PAPER_SCALE = 4  # the paper is estimated on a picture this many times smaller
SEARCH_STEP = 4  # rules are looked for in every fourth column
FOLLOW_STEP = 2  # and followed in every second one
MIN_CONTRAST = 0.12  # writing must be at least this much darker than the paper


@dataclass
class InkPage:
    """A straightened page without its paper."""

    ink: np.ndarray  # 0 for paper, 1 for typical ink
    stroke: float  # pen width in pixels
    darkness: float  # grey level of the ink on white paper, 0 to 255
    line_height: float = 0.0  # distance between lines; known once the lines are found


Rule = tuple[int, np.ndarray]  # first column, and the row in each column from there


def read_page(grey: np.ndarray) -> InkPage | None:
    """Remove paper, shadows, ruled lines and crossed-out words. None if the page has no ink."""
    grey = shrink(grey)
    dark = darkness_of(grey)
    level, _ = cv2.threshold((dark * 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    level = max(level / 255, MIN_CONTRAST)
    if (dark > level).mean() < 0.0005:
        return None
    typical = np.median(dark[dark > level])
    # Paper noise goes to 0 and typical ink to 1; the soft edges of strokes stay soft.
    ink = np.clip((dark - np.float32(0.45 * level)) / np.float32(typical - 0.45 * level), 0, 1)
    dark = np.round(dark * 255).astype(np.uint8)  # a quarter of the memory while the rules are erased
    stroke = stroke_width(ink > SOLID)
    stroke = erase_ruled_lines(ink, stroke)
    for unwanted in (crossed_out, specks_and_folds):
        ink[unwanted(ink > SOLID, stroke)] = 0
    if (ink > SOLID).mean() < 0.0005:
        return None  # nothing but rules or dirt
    inside = cv2.erode((ink > SOLID).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    darkness = 255 - np.median(dark[inside]) if inside.any() else 255 * (1 - typical)
    return InkPage(straighten(ink), stroke, float(darkness))


def darkness_of(grey: np.ndarray) -> np.ndarray:
    """How much darker than the paper around it each pixel is: 0 for paper, 1 for black."""
    height, width = grey.shape
    # Paper changes slowly from place to place, so a much smaller picture is enough to estimate it.
    small_size = max(1, width // PAPER_SCALE), max(1, height // PAPER_SCALE)
    small = cv2.resize(grey, small_size, interpolation=cv2.INTER_AREA)
    # A closing wider than any pen stroke estimates the paper under the ink.
    size = max(15, min(height, width) // 20)
    kernel = max(3, round(size / PAPER_SCALE)) | 1
    paper = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((kernel, kernel), np.uint8)).astype(np.float32)
    inside = 1 - surroundings(paper).astype(np.float32)
    # Blurred without the table, whose dark edge would otherwise look like ink.
    sigma = size / 2 / PAPER_SCALE
    weight = np.maximum(cv2.GaussianBlur(inside, (0, 0), sigma), 1e-3)
    paper = np.maximum(cv2.GaussianBlur(paper * inside, (0, 0), sigma) / weight, 1)
    paper = cv2.resize(paper, (width, height), interpolation=cv2.INTER_LINEAR)
    dark = np.clip(1 - grey / paper, 0, 1)
    if (inside < 1).any():
        dark *= cv2.resize(inside, (width, height), interpolation=cv2.INTER_NEAREST)
    return dark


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
    found = find_both_ways(ink, stroke)
    rules, pen = np.zeros(ink.shape, np.uint8), stroke
    if any(found):
        trial = ink.copy()
        erase_both_ways(trial, found, stroke)
        pen = max(stroke, stroke_width(trial > SOLID))
        del trial
        rules = erase_both_ways(ink, found, pen)
        near = cv2.dilate((rules > 0).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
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


def find_both_ways(ink: np.ndarray, stroke: float) -> tuple[list[Rule], list[Rule]]:
    """The level rules, and the upright ones as if the page lay on its side."""
    height, width = ink.shape
    # The height counts too: on a narrow strip turned sideways, an alif is long compared with the width.
    straight = max(width // 8, height // 12)
    tones = np.round(ink * 255).astype(np.uint8)  # small, because it is needed lying on its side as well
    # Tall letters stand above each other, so an upright line must be longer to be a margin.
    return (find_rules(tones, straight, straight, stroke),
            find_rules(np.ascontiguousarray(tones.T), straight, max(height, width) // 4, stroke))


def erase_both_ways(ink: np.ndarray, found: tuple[list[Rule], list[Rule]], pen: float) -> np.ndarray:
    """Erase level and upright rules. Returns how many of them ran through each pixel."""
    count = np.zeros(ink.shape, np.uint8)
    for picture, seen, rules in ((ink, count, found[0]), (ink.T, count.T, found[1])):
        done = np.zeros(picture.shape, bool)
        for start, rows in rules:
            mark_rule(done, start, rows)
            erase_rule(picture, start, rows, pen)
        seen += done
    return count


def mark_rule(done: np.ndarray, start: int, rows: np.ndarray) -> None:
    """Note where a rule is, with a little room on both sides."""
    columns, middle = np.arange(start, start + len(rows)), np.round(rows).astype(int)
    for offset in range(-3, 4):
        done[np.clip(middle + offset, 0, len(done) - 1), columns] = True


def find_rules(tones: np.ndarray, straight: int, shortest: int, stroke: float) -> list[Rule]:
    """Follow each rule across the page. `tones` is the ink from 0 to 255.

    Rules on a photo slope and curve, so only a `straight` stretch of each is looked for at first. A line
    with less than `shortest` columns to be seen is no rule, nor is one that is mostly gaps and writing.
    """
    solid = (tones > SOLID * 255).astype(np.uint8)
    thick = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((int(1.5 * stroke) + 2, 1), np.uint8))
    # Letters and other rules interrupt a rule.
    thin = cv2.morphologyEx(solid & ~thick, cv2.MORPH_CLOSE, np.ones((1, int(3 * stroke) | 1), np.uint8))
    # One pixel of tolerance on each side, for the bend of a rule within one piece.
    thin = cv2.dilate(thin, np.ones((3, 1), np.uint8))[:, ::SEARCH_STEP]
    count, labels, stats, centres = cv2.connectedComponentsWithStats(
        straight_stretches(thin, straight // SEARCH_STEP), connectivity=8)
    seeds = []
    for label in sorted(range(1, count), key=lambda c: -stats[c, 2]):
        column = int(centres[label][0])
        # The two lines of a double rule can hang together.
        hit = np.flatnonzero(labels[:, column] == label)
        runs = np.split(hit, np.flatnonzero(np.diff(hit) > 1) + 1)
        seeds += [(float(run.mean()), column * SEARCH_STEP) for run in runs if len(run)]
    if not seeds:
        return []
    done, rules = np.zeros(tones.shape, bool), []
    right, left = (follow(tones, seeds, stroke, direction) for direction in (1, -1))
    for (row, column), (after, seen_after), (before, seen_before) in zip(seeds, right, left):
        if done[int(row), column]:
            continue  # another stretch of a rule that was already followed
        rows, start = np.concatenate([before[::-1], after[1:]]), column - len(before) + 1
        if seen_after + seen_before < max(shortest, 0.4 * len(rows)):
            continue
        mark_rule(done, start, rows)
        rules.append((start, rows))
    return rules


def straight_stretches(thin: np.ndarray, length: int) -> np.ndarray:
    """Mark straight pieces of at least `length` columns that slope up to 10 degrees.

    The columns of `thin` are `SEARCH_STEP` apart on the page.
    """
    # A rule goes on beyond the picture, so half of a stretch is enough at the edge.
    half = length // 2
    thin = np.pad(thin, ((0, 0), (half, half)), constant_values=1)
    found = np.zeros_like(thin)
    for slope in np.arange(-0.18, 0.181, 0.015) * SEARCH_STEP:
        # First only the starts of long enough pieces stay, then the pieces grow back to their length.
        starts = joined_along(thin, slope, length, np.bitwise_and, 1)
        if starts.any():
            found |= joined_along(starts, slope, length, np.bitwise_or, -1)
    return np.ascontiguousarray(found[:, half:found.shape[1] - half])


def joined_along(mask: np.ndarray, slope: float, length: int, join: np.ufunc, direction: int) -> np.ndarray:
    """Join each pixel with the next `length` - 1 ones on a sloping line. Every round doubles what is joined."""
    have = 1
    while have < length:
        step = min(have, length - have)
        # Rounded from the start of the line, so that the errors of the rounds do not add up.
        down = round(slope * (have + step - 1)) - round(slope * (have - 1))
        mask = join(mask, moved(mask, direction * down, direction * step))
        have += step
    return mask


def moved(mask: np.ndarray, down: int, along: int) -> np.ndarray:
    """The mask with each pixel taken from `down` rows below and `along` columns further."""
    height, width = mask.shape
    result = np.zeros_like(mask)
    result[max(0, -down):height - max(0, down), max(0, -along):width - max(0, along)] = \
        mask[max(0, down):height - max(0, -down), max(0, along):width - max(0, -along)]
    return result


def follow(tones: np.ndarray, seeds: list[tuple[float, int]], stroke: float,
           direction: int) -> list[tuple[np.ndarray, int]]:
    """Follow rules from their seeds to the right (1) or left (-1), straight on where writing covers them.

    All rules at once, so that the slow loop over the columns runs only once. For each rule: its row in
    every column until it ends, and the number of columns in which it was seen.
    """
    height, width = tones.shape
    reach = int(stroke) + 1
    offsets = np.arange(-reach, reach + 1)
    pixels = tones.ravel()
    row, column = np.array([seed[0] for seed in seeds]), np.array([seed[1] for seed in seeds])
    steps, many = width // FOLLOW_STEP + 1, len(seeds)
    track = np.zeros((steps, many), np.float32)
    length, missing, seen = np.zeros(many, int), np.zeros(many, int), np.zeros(many, int)
    slope, usual = np.zeros(many), np.full(many, np.nan)  # `usual` is the amount of ink across the rule
    on = np.arange(many)  # the rules that have not ended yet
    for step in range(steps):
        at = column[on] + direction * FOLLOW_STEP * step
        on_page = (at >= 0) & (at < width) & (row[on] > reach) & (row[on] < height - reach - 1)
        on, at = on[on_page], at[on_page]
        if not len(on):
            break
        here = row[on]
        track[step, on] = here
        length[on] += 1
        middle = (here + 0.5).astype(int)
        around = pixels[(middle[:, None] + offsets) * width + at[:, None]] / 255
        amount = around.sum(1)
        there = amount >= 0.3
        missing[on] = np.where(there, 0, missing[on] + 1)
        first = np.isnan(usual[on])
        # Only ink that is no thicker than the rule shows where the rule is.
        clear = there & (first | (amount < 1.4 * usual[on]))
        some = on[clear]
        error = around[clear] @ offsets / amount[clear] + middle[clear] - here[clear]
        usual[some] = np.where(first[clear], amount[clear], 0.9 * usual[some] + 0.1 * amount[clear])
        slope[some] = np.clip(slope[some] + 0.003 * FOLLOW_STEP * error, -0.25, 0.25)
        row[some] += 0.28 * error
        seen[some] += 1
        on = on[missing[on] <= 12 * stroke / FOLLOW_STEP]
        row[on] += FOLLOW_STEP * slope[on]
    result = []
    for k in range(many):
        kept = max(1, length[k] - missing[k])
        columns = np.arange((kept - 1) * FOLLOW_STEP + 1)
        rows = np.interp(columns, columns[::FOLLOW_STEP], track[:kept, k])
        result.append((rows, int(seen[k]) * FOLLOW_STEP))
    return result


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
    if not blobs.any():
        return np.zeros(solid.shape, bool)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    # Tight loops make small blobs in good words, so the blob must be a large part of the piece.
    scribbled = np.bincount(labels[blobs > 0], minlength=count) > 0.45 * stats[:, 4]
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
def guess_line_counts(ink: np.ndarray) -> list[int]:
    """Possible numbers of lines, the likeliest first, from the repeat distances of the row profile."""
    profile = ink.sum(1)
    rows = np.flatnonzero(profile > 0.02 * profile.max())
    profile = profile[rows[0]:rows[-1] + 1]
    centred = smooth(profile, 2) - smooth(profile, len(profile) / 6)
    match = np.correlate(centred, centred, "full")[len(centred) - 1:]
    low, high = max(12, len(profile) // 30), max(14, len(profile) // 2)
    peaks = [i for i in range(low, min(high, len(match))) if match[i] >= match[max(0, i - 5):i + 6].max()]
    # Not corrected for length: that favours one line distance over its multiples.
    peaks.sort(key=lambda i: -match[i])
    return list(dict.fromkeys(max(1, round(len(profile) / i)) for i in peaks)) or [1]


def split_lines(ink: np.ndarray, centres: list[int]) -> list[np.ndarray]:
    """One cropped ink picture per written line, top to bottom. `centres` are the rows of the lines."""
    if len(centres) == 1:
        return [crop(ink)]
    count = len(centres)
    # Added up downwards, the seams give the number of the line that each pixel is on.
    region = np.zeros((ink.shape[0] + 1, ink.shape[1]), np.uint8)
    for seam in seams_between(ink, centres):
        region[seam + 1, np.arange(ink.shape[1])] += 1
    np.cumsum(region, 0, np.uint8, region)
    # A whole stroke belongs to one line, even when its tail crosses the seam.
    strokes, labels = cv2.connectedComponents((ink > PALE).astype(np.uint8), connectivity=8)
    at = np.flatnonzero(ink)  # only a small part of a page is ink, so the rest works on those pixels alone
    values, stroke, line_of = ink.ravel()[at], labels.ravel()[at], region.ravel()[at].astype(int)
    votes = np.bincount(stroke * count + line_of, values, strokes * count).reshape(strokes, count)
    share = votes / np.maximum(votes.sum(1, keepdims=True), 1e-6)
    whole = share.max(1) > 0.75
    line_of = np.where(whole[stroke] & (stroke > 0), share.argmax(1)[stroke], line_of)
    rows, columns = np.divmod(at, ink.shape[1])
    lines = [picture_of(rows[own], columns[own], values[own]) for own in (line_of == i for i in range(count))]
    return [line for line in lines if min(line.shape) >= 10]


def picture_of(rows: np.ndarray, columns: np.ndarray, values: np.ndarray, margin: int = 2) -> np.ndarray:
    """Put pixels into a picture that is just large enough for the solid ones."""
    solid = values > PALE
    if not solid.any():
        return np.zeros((1, 1), np.float32)
    top, left = max(0, rows[solid].min() - margin), max(0, columns[solid].min() - margin)
    height, width = rows[solid].max() + margin + 1 - top, columns[solid].max() + margin + 1 - left
    inside = (rows >= top) & (rows < top + height) & (columns >= left) & (columns < left + width)
    picture = np.zeros((height, width), np.float32)
    picture[rows[inside] - top, columns[inside] - left] = values[inside]
    return picture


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
    here = np.arange(top + offsets[0], bottom + 1)
    before = here[:, None] - offsets  # for each row, the rows where the line above can be
    outside = before < 0
    for i in range(1, count):
        options = score[i - 1, before] - unevenness
        options[outside] = -np.inf
        k = options.argmax(1)
        best = np.take_along_axis(options, k[:, None], 1)[:, 0]
        score[i, here], back[i, here] = best + dense[here], here - offsets[k]
    centres = [int(np.argmax(score[-1]))]
    for i in range(count - 1, 0, -1):
        centres.append(int(back[i, centres[-1]]))
    return centres[::-1]


def seams_between(ink: np.ndarray, centres: list[int]) -> np.ndarray:
    """Between each two lines, the path from the left edge to the right that crosses as little ink as possible."""
    page_width = ink.shape[1]
    # Two columns are taken together, and the one with more ink counts.
    ink = np.maximum(ink[:, :page_width // 2 * 2:2], ink[:, 1::2])
    heights = np.diff(centres)
    count, tallest, width = len(heights), int(heights.max()), ink.shape[1]
    # All paths at once, so that the slow loop over the columns runs only once.
    cost = np.full((width, count, tallest + 2), np.inf, np.float32)
    for k, (top, height) in enumerate(zip(centres, heights)):
        from_middle = np.abs(np.arange(height) - height / 2) / height
        cost[:, k, 1:height + 1] = (ink[top:top + height] * 3 + (0.03 + 0.15 * from_middle[:, None] ** 2)).T
    back = np.zeros((width, count, tallest), np.int8)
    total = cost[0]
    for x in range(1, width):
        up, same, down = total[:, :-2] + 0.02, total[:, 1:-1], total[:, 2:] + 0.02
        best = np.minimum(np.minimum(up, same), down)
        back[x] = np.where(up == best, -1, np.where(same == best, 0, 1))
        total = cost[x]
        total[:, 1:-1] += best
    seams = np.zeros((count, width), int)
    seams[:, -1] = total[:, 1:-1].argmin(1)
    each = np.arange(count)
    for x in range(width - 1, 0, -1):
        seams[:, x - 1] = np.clip(seams[:, x] + back[x, each, seams[:, x]], 0, heights - 1)
    seams = np.pad(np.repeat(seams, 2, 1), ((0, 0), (0, page_width % 2)), mode="edge")
    return seams + np.array(centres[:-1])[:, None]


def crop(ink: np.ndarray, margin: int = 2) -> np.ndarray:
    ys, xs = np.nonzero(ink > PALE)
    if len(ys) == 0:
        return ink[:1, :1]
    # A copy, because a slice would keep the whole page in memory for every line.
    return ink[max(0, ys.min() - margin):ys.max() + margin + 1,
               max(0, xs.min() - margin):xs.max() + margin + 1].copy()


def smooth(values: np.ndarray, sigma: float) -> np.ndarray:
    size = int(4 * sigma + 0.5) * 2 + 1
    return cv2.GaussianBlur(values.astype(np.float64)[None], (size, 1), sigma, borderType=cv2.BORDER_CONSTANT)[0]
