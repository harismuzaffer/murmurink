"""Cut a page with known text into reusable pieces of the writer's own ink."""
from dataclasses import dataclass, field

import cv2
import numpy as np

import page
from shaping import Letter, clean, split_paws

INK = 0.35   # ink level that counts as "pen touched here"


@dataclass
class Piece:
    """One letter cut from the page. `cut_right`/`cut_left` are absolute columns in the line."""
    letter: Letter
    centre: float
    certainty: float = 0.0   # how sure the recogniser is that this ink is this letter
    cut_right: int = 0
    cut_left: int = 0
    cut_cost_right: float = 0.0
    cut_cost_left: float = 0.0
    marks: list = field(default_factory=list)   # connected-component labels of dots and hamzas


@dataclass
class Group:
    """One connected group of letters (PAW) found on the page."""
    pieces: list
    labels: list          # connected-component labels of the body strokes
    word: int
    line: int
    ok: bool = True
    owner: np.ndarray | None = None   # for every line pixel: 1 + index of the letter that owns it


@dataclass
class Line:
    ink: np.ndarray
    labels: np.ndarray
    baseline: np.ndarray  # row of the writing line for every column
    groups: list
    score: float
    pitch: float
    text: str


def extract_page(gray, text_lines, recogniser, font):
    """Return (lines, stroke width). `text_lines` has one string per written line."""
    ink, stroke = page.ink_map(gray)
    ink = page.deskew(ink)
    text_lines = [clean(t).strip() for t in text_lines if t.strip()]
    result = []
    for number, (line_ink, text) in enumerate(zip(page.split_lines(ink, len(text_lines)), text_lines)):
        cropped, _ = page.crop(line_ink)
        if min(cropped.shape) < 10:
            continue
        spans, score = recogniser.align(cropped, text)
        result.append(extract_line(cropped, text, spans, score, stroke, number, font))
    return result, stroke


def extract_line(ink, text, spans, score, stroke, number, font):
    solid = (ink > INK).astype(np.uint8)
    count, labels, stats, centroids = cv2.connectedComponentsWithStats(solid, connectivity=8)
    letters_on_line = max(1, sum(c != " " for c in text))
    pitch = ink.shape[1] / (letters_on_line + 0.7 * text.count(" "))
    groups = expected_groups(text, spans, number)
    baseline = find_baseline(ink, pitch)

    pen = max(stroke, 0.12 * pitch)     # thin pens draw dots as dashes that are wide for the stroke
    is_mark, is_speck = np.zeros(count, bool), np.zeros(count, bool)
    for c in range(1, count):
        x, y, w, h, area = stats[c]
        is_mark[c] = max(w, h) < max(5.2 * stroke, 0.6 * pitch) and area < 2.5 * pen * max(5.2 * pen, 0.6 * pitch)
        # A paler or tinier blot than any pen dot would otherwise take the place of a real dot.
        is_speck[c] = area < 0.4 * stroke ** 2 or ink[y:y + h, x:x + w][labels[y:y + h, x:x + w] == c].max() < 0.6
    is_mark &= ~is_speck
    small = is_mark | is_speck
    match_bodies(groups, stats, small, pitch, baseline)
    release_floating_strokes(groups, stats, small, pitch, baseline)
    # Punctuation is no longer free to be a dot; released strokes now are.
    is_mark = small & ~is_speck
    line = Line(ink, labels, baseline, groups, score, pitch, text)
    for group in groups:
        if group.ok:
            cut_group(line, group, stroke, font)
    attach_marks(line, stats, centroids, is_mark, stroke)
    attach_lids(line, stats, small, stroke)
    return line


def expected_groups(text, spans, number):
    """Groups in writing order with the x position the recogniser saw for every letter."""
    groups, position = [], 0
    for word_index, word in enumerate(text.split(" ")):
        for letters in split_paws(word):
            pieces = []
            for letter in letters:
                own = spans[position:position + len(letter.text)]
                pieces.append(Piece(letter, float(np.mean([(s + e) / 2 for s, e, _ in own])), min(c for *_, c in own)))
                position += len(letter.text)
            groups.append(Group(pieces, [], word_index, number))
        position += 1
    return groups


def find_baseline(ink, pitch):
    """Follow the densest row in a sliding window, then smooth it into a gentle curve."""
    h, w = ink.shape
    window = int(5 * pitch) | 1
    dense = cv2.blur(ink.astype(np.float32), (window, 1), borderType=cv2.BORDER_CONSTANT)
    dense = cv2.GaussianBlur(dense, (0, 0), sigmaX=0.1, sigmaY=max(1.0, pitch / 14))
    step = max(4, int(pitch))
    columns = np.arange(0, w, step)
    rows = dense[:, columns]
    rows = rows / (rows.max() + 1e-6)
    # Dynamic programme keeps the baseline from jumping between strokes.
    y = np.arange(h)
    jump = 0.6 * ((y[:, None] - y[None, :]) / (0.35 * pitch)) ** 2
    total, back = rows[:, 0].copy(), []
    for k in range(1, len(columns)):
        options = total[None, :] - jump
        back.append(options.argmax(1))
        total = options.max(1) + rows[:, k]
    path = [int(total.argmax())]
    for b in reversed(back):
        path.append(int(b[path[-1]]))
    path = np.array(path[::-1], float)
    degree = min(3, len(columns) - 1)
    curve = np.polyval(np.polyfit(columns, path, degree), np.arange(w)) if degree else np.full(w, path[0])
    return np.clip(curve, 0, h - 1)


def share_strokes(mask, pieces, baseline):
    """Decide which letter owns each pixel after snipping only the joining stroke.

    A straight top-to-bottom cut would slice the arm of a kaf that hangs over the next letter.
    Snipping the joining stroke and following what stays connected keeps such arms whole.
    """
    snipped = mask.astype(np.uint8)
    joints = []
    for k, piece in enumerate(pieces[:-1]):
        x = piece.cut_left
        rows = np.flatnonzero(mask[:, x])
        if len(rows) == 0:
            continue
        runs = np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1)
        joint = min(runs, key=lambda r: abs(r.mean() - baseline[x]))
        snipped[joint, x] = 0
        joints.append((k, x, joint))
    columns = np.arange(mask.shape[1])
    by_column = np.zeros(mask.shape[1], np.uint8)
    for k, piece in enumerate(pieces):
        by_column[(columns >= piece.cut_left) & (columns < piece.cut_right)] = k + 1
    owner = np.where(mask, by_column[None, :], 0).astype(np.uint8)
    # 4-connectivity, so the one-pixel snip really separates the two sides.
    count, parts = cv2.connectedComponents(snipped, connectivity=4)
    touching = [set() for _ in range(count)]
    for k, x, joint in joints:
        for part in np.unique(parts[joint, x - 1]) if x else []:
            touching[part].add(k + 1)          # left side: the next letter
        for part in np.unique(parts[joint, min(x + 1, mask.shape[1] - 1)]):
            touching[part].add(k)              # right side: this letter
    for part in range(1, count):
        if len(touching[part]) == 1:
            owner[parts == part] = touching[part].pop() + 1
        elif len(touching[part]) > 1 and max(touching[part]) - min(touching[part]) >= 1:
            # A letter between two cuts touches both with the same index; anything else is a loop
            # that one snip cannot open, so both neighbours are marked as badly cut.
            for k, x, joint in joints:
                if {k, k + 1} <= touching[part]:
                    pieces[k].cut_cost_left += 1.0
                    pieces[k + 1].cut_cost_right += 1.0
    return owner


def attach_lids(line, stats, taken, stroke):
    """A long stroke that no group claimed, right above a kaf or tah, is the letter's missing part."""
    claimed = {c for g in line.groups if g.ok for c in g.labels}
    for c in range(1, len(stats)):
        if c in claimed or taken[c]:
            continue
        x, y, w, h, _ = stats[c]
        for group in line.groups:
            if not group.ok:
                continue
            for index, piece in enumerate(group.pieces):
                overlap = min(x + w, piece.cut_right + 3 * stroke) - max(x, piece.cut_left - 3 * stroke)
                if piece.letter.text in "كطظ" and overlap > 0.5 * w and w < 2.5 * line.pitch:
                    group.owner[line.labels == c] = index + 1
                    group.labels.append(c)
                    claimed.add(c)
                    break
            if c in claimed:
                break


def is_small(group):
    """Punctuation and the lone hamza can be as small as a dot."""
    text = group.pieces[0].letter.text
    return len(group.pieces) == 1 and (text == "ء" or not text[0].isalnum())


def match_bodies(groups, stats, is_mark, pitch, baseline):
    """Match strokes on paper to letter groups in the text, in right-to-left order."""
    # Isolated hamza and punctuation are small, so small strokes near the line may be bodies too.
    centre_x = stats[:, 0] + stats[:, 2] / 2
    centre_y = stats[:, 1] + stats[:, 3] / 2
    bodies = [c for c in range(1, len(stats)) if not is_mark[c]]
    small = {id(g) for g in groups if is_small(g)}
    big_groups = groups
    bodies.sort(key=lambda c: -centre_x[c])
    n, m = len(bodies), len(big_groups)
    wanted = []
    for g in big_groups:
        xs = [p.centre for p in g.pieces]
        wanted.append((min(xs) - 0.5 * pitch, max(xs) + 0.5 * pitch))

    def mismatch(cs, gs):
        left = min(stats[c, 0] for c in cs)
        right = max(stats[c, 0] + stats[c, 2] for c in cs)
        low, high = min(wanted[g][0] for g in gs), max(wanted[g][1] for g in gs)
        return (abs(left - low) + abs(right - high)) / pitch * 0.5

    best = np.full((n + 1, m + 1), np.inf)
    best[0, 0] = 0
    step = {}
    for i in range(n + 1):
        for j in range(m + 1):
            if not np.isfinite(best[i, j]):
                continue
            moves = []
            if i < n:
                moves.append((1, 0, 1.6))                       # stray stroke
            if j < m:
                moves.append((0, 1, 0.4 if id(big_groups[j]) in small else 2.2))   # group not found
            if i < n and j < m:
                moves += [(k, 1, mismatch(bodies[i:i + k], [j]) + 0.7 * (k - 1)) for k in range(1, min(4, n - i) + 1)]
                moves += [(1, k, mismatch([bodies[i]], range(j, j + k)) + 0.8 * (k - 1)) for k in range(2, min(4, m - j) + 1)]
            for di, dj, cost in moves:
                if best[i, j] + cost < best[i + di, j + dj]:
                    best[i + di, j + dj] = best[i, j] + cost
                    step[i + di, j + dj] = (di, dj, cost)
    for g in groups:
        g.ok = False
    i, j = n, m
    while (i, j) != (0, 0):
        di, dj, cost = step[i, j]
        i, j = i - di, j - dj
        if di and dj == 1 and cost < 2.5:
            big_groups[j].labels = bodies[i:i + di]
            big_groups[j].ok = True
        # Groups that touch each other (dj > 1) are skipped: their ink cannot be separated safely.
    for g in groups:
        if id(g) in small and not g.ok:
            near = [c for c in range(1, len(stats)) if is_mark[c] and abs(centre_x[c] - g.pieces[0].centre) < 0.6 * pitch
                    and centre_y[c] > baseline[int(np.clip(centre_x[c], 0, len(baseline) - 1))] - 0.9 * pitch]
            if near:
                pick = min(near, key=lambda c: abs(centre_x[c] - g.pieces[0].centre))
                g.labels, g.ok = [pick], True
                is_mark[pick] = False


def release_floating_strokes(groups, stats, small, pitch, baseline):
    """A letter body is one stroke. A short loose stroke far from the writing line is a dash-like dot
    or a hamza that was taken for a body, except above kaf and tah, whose upper stroke may be loose."""
    for group in groups:
        if not group.ok or len(group.labels) < 2 or any(p.letter.text in "كطظ" for p in group.pieces):
            continue
        main = max(group.labels, key=lambda c: stats[c, 4])
        kept = []
        for c in group.labels:
            x, y, w, h, area = stats[c]
            line_y = baseline[int(np.clip(x + w / 2, 0, len(baseline) - 1))]
            floats = y > line_y + 0.15 * pitch or y + h < line_y - 0.3 * pitch
            if c != main and floats and max(w, h) < 1.1 * pitch and area < 0.5 * stats[main, 4]:
                small[c] = True
            else:
                kept.append(c)
        group.labels = kept


def cut_group(line, group, stroke, font):
    """Choose the columns where the pen joins one letter to the next."""
    mask = np.isin(line.labels, group.labels)
    columns = np.flatnonzero(mask.any(0))
    left, right = int(columns[0]), int(columns[-1]) + 1
    pieces = group.pieces
    pieces[0].cut_right, pieces[-1].cut_left = right, left
    if len(pieces) == 1:
        group.owner = mask.astype(np.uint8)
        return
    body = mask[:, left:right]
    thickness = body.sum(0)
    runs = (np.diff(np.pad(body.astype(np.int8), ((1, 0), (0, 0))), axis=0) == 1).sum(0)
    rows = np.arange(body.shape[0])[:, None]
    centre = (body * rows).sum(0) / np.maximum(thickness, 1)
    base = line.baseline[left:right]
    ink_cost = np.maximum(0, thickness / stroke - 1.2) * 0.6 + 0.3 * (runs > 1) + 0.12 * np.abs(centre - base) / stroke
    # Letters join on or above the writing line. Thin ink below it is the bottom of a bowl (ya, nun).
    ink_cost += 0.5 * np.maximum(0, (centre - base) / stroke - 0.7)
    ink_cost[thickness == 0] = 0.3
    xs = np.arange(left, right)
    # Recogniser peaks can lie outside the stroke; squeeze them in evenly.
    peaks = np.array([p.centre for p in pieces])
    if peaks[0] > right or peaks[-1] < left or np.any(np.diff(peaks) >= 0):
        peaks = np.interp(peaks, [peaks.min(), peaks.max()], [left + 0.1 * (right - left), right - 0.1 * (right - left)])
    width, count = len(xs), len(pieces)
    # Typical letter proportions from the base font, scaled to this group's width.
    share = np.array([font.width(p.letter) for p in pieces], float)
    share *= width / share.sum()
    # Dynamic programme over cut columns, right to left. `size` is the letter width between two cuts.
    size = xs[None, :] - xs[:, None]                      # size[new cut, earlier cut]
    legal = size >= max(2, int(stroke))

    def width_cost(k, values):
        return 0.5 * np.log(np.maximum(values, 1) / share[k]) ** 2

    total, back = None, []
    for k in range(count - 1):
        target = (peaks[k] + peaks[k + 1]) / 2
        room = max(0.5 * line.pitch, (peaks[k] - peaks[k + 1]) / 2)
        cost = ink_cost + 0.9 * (np.abs(xs - target) / room) ** 2
        if k == 0:
            first = right - xs
            total = np.where(first >= stroke, cost + width_cost(0, first), np.inf)
        else:
            options = np.where(legal, total[None, :] + width_cost(k, size), np.inf)
            back.append(options.argmin(1))
            total = options.min(1) + cost
    last = xs - left
    total = np.where(last >= stroke, total + width_cost(count - 1, last), np.inf)
    x = int(np.argmin(total))
    if not np.isfinite(total[x]):
        group.ok = False
        return
    for k in range(count - 2, -1, -1):
        pieces[k].cut_left = pieces[k + 1].cut_right = left + x
        pieces[k].cut_cost_left = pieces[k + 1].cut_cost_right = float(ink_cost[x])
        if k:
            x = int(back[k - 1][x])
    group.owner = share_strokes(mask, pieces, line.baseline)


def mark_is_complete(piece, stats, pen):
    """Check that the ink above or below a letter can really be its dots.

    Two or three dots may be joined into one dash, but one small dot means the others were missed.
    """
    kind = piece.letter.mark[1]
    size = [max(stats[c, 2:4]) / pen for c in piece.marks]
    if kind == "1":
        return size[0] < 3.5
    if kind == "2":
        return len(size) == 2 or size[0] >= 2.0
    if kind == "3":
        return len(size) == 3 or sum(size) >= 3.0
    return size[0] >= 1.6      # a hamza or madda is a small stroke, not a dot


def attach_marks(line, stats, centroids, is_mark, stroke):
    """Give each dot or hamza to the letter that needs one on that side."""
    limits = {"1": 1, "2": 2, "3": 3, "hamza": 1, "madda": 2}
    pieces = [(g, p) for g in line.groups if g.ok for p in g.pieces]
    pairs = []
    for c in np.flatnonzero(is_mark):
        x, y = centroids[c]
        base = line.baseline[int(np.clip(x, 0, len(line.baseline) - 1))]
        for g, p in pieces:
            if not p.letter.mark:
                continue
            side = p.letter.mark[0]
            if (side == "above" and y > base + 2.5 * stroke) or (side == "below" and y < base - 1.0 * stroke):
                continue
            outside = max(0, p.cut_left - x, x - p.cut_right)
            middle = abs(x - (p.cut_left + p.cut_right) / 2)
            pairs.append((outside + 0.35 * middle, int(c), p))
    used = set()
    for distance, c, p in sorted(pairs, key=lambda t: t[0]):
        if c in used or distance > 1.0 * line.pitch or len(p.marks) >= limits[p.letter.mark[1]]:
            continue
        p.marks.append(c)
        used.add(c)
    for _, p in pieces:
        if p.marks and p.letter.mark and not mark_is_complete(p, stats, max(stroke, 0.12 * line.pitch)):
            p.marks = []
    # A detached stroke that no dotted letter wants belongs to the body under it (kaf lid, tah bar).
    for c in np.flatnonzero(is_mark):
        if c in used:
            continue
        x, y = centroids[c]
        if y > line.baseline[int(np.clip(x, 0, len(line.baseline) - 1))] - 2.5 * stroke:
            continue
        for g, p in pieces:
            if p.letter.text in "كطظ" and p.cut_left - stroke <= x <= p.cut_right + stroke:
                p.marks.append(int(c))
                break
