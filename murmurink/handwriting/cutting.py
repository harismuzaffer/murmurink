"""Cut a written line, whose text is known, into the ink of its single letters."""
import zlib
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from murmurink.handwriting.base_font import BaseFont
from murmurink.handwriting.letters import Letter, order_on_paper, split_groups

INK = 0.35  # ink level that counts as "the pen touched here"
MARK_ABOVE, MARK_BELOW = 3.2, 1.6  # how far from the writing line dots can be, in letter widths
MAX_DOT = 3.0  # longest side of a dot in pen widths; harakat are longer
LOOSE_STROKES = "كطظکگ"  # letters whose upper stroke is often not connected to the rest


@dataclass
class Found:
    """Where one character was found. `certainty` is a log-probability: 0 is sure, below -2.5 is lost."""

    left: float
    right: float
    certainty: float

    @property
    def centre(self) -> float:
        """Middle of the character in picture columns."""
        return (self.left + self.right) / 2


@dataclass
class Piece:
    """One letter on the page. `right` and `left` are the columns where it was cut."""

    letter: Letter
    centre: float  # where the reader saw it
    certainty: float
    right: int = 0
    left: int = 0
    right_cost: float = 0.0  # how unclean the cut is
    left_cost: float = 0.0
    marks: list[int] = field(default_factory=list)  # labels of its dots or hamza
    misnamed: bool = False  # probably not this letter, so not to be learned


@dataclass
class Group:
    """Letters written in one connected stroke."""

    pieces: list[Piece]
    word: int
    labels: list[int] = field(default_factory=list)  # labels of its strokes; empty if it was not found
    box: tuple[slice, slice] | None = None  # the part of the line that `owned` covers
    owned: np.ndarray | None = None
    line_shape: tuple[int, int] = (0, 0)

    @property
    def owner(self) -> np.ndarray:
        """For each pixel of the line: 1 + index of the piece it belongs to. A copy; assign it to change it.

        Only the part around the letters is kept: whole lines took 300 MB for each page of a phone photo.
        """
        whole = np.zeros(self.line_shape, np.uint8)
        if self.box:
            whole[self.box] = self.owned
        return whole

    @owner.setter
    def owner(self, whole: np.ndarray) -> None:
        self.line_shape, self.box = whole.shape, None
        rows, columns = np.flatnonzero(whole.any(1)), np.flatnonzero(whole.any(0))
        if len(rows):
            self.box = slice(rows[0], rows[-1] + 1), slice(columns[0], columns[-1] + 1)
            self.owned = whole[self.box].astype(np.uint8)  # a copy, so that `whole` can go


@dataclass
class Line:
    """A line of writing taken apart. A finished line is `packed`: its pictures are compressed."""

    ink: np.ndarray | None
    labels: np.ndarray | None  # connected strokes
    stats: np.ndarray  # box and area of each stroke
    baseline: np.ndarray  # row of the writing line, per column
    pitch: float  # average width of a letter
    stroke: float  # pen width
    groups: list[Group]
    text_is_guessed: bool = False  # read by the reader, which makes mistakes
    packed: tuple[bytes, bytes, tuple[int, int]] | None = None  # ink, labels, and the shape of both

    def pack(self) -> None:
        """Compress the pictures, because the lines of all pages are in memory together."""
        ink = np.round(self.ink * 255).astype(np.uint8)
        labels = self.labels.astype(np.int32)
        self.packed = zlib.compress(ink.tobytes(), 1), zlib.compress(labels.tobytes(), 1), ink.shape
        self.ink = self.labels = None

    def unpacked(self) -> "Line":
        """The line with its pictures. Keep it only for as long as it is needed."""
        ink, labels, shape = self.packed
        ink = np.frombuffer(zlib.decompress(ink), np.uint8).reshape(shape).astype(np.float32) / 255
        labels = np.frombuffer(zlib.decompress(labels), np.int32).reshape(shape)
        return replace(self, ink=ink, labels=labels, packed=None)

    def around(self, group: Group) -> tuple["Line", Group]:
        """The part of the line around a group, and the group as it lies there: whole lines are slow to search."""
        strokes = [*group.labels, *(label for piece in group.pieces for label in piece.marks)]
        left, top, width, height, _ = self.stats[strokes].T
        room = 8
        rows = slice(max(0, top.min() - room), (top + height).max() + room)
        columns = slice(max(0, left.min() - room), (left + width).max() + room)
        pieces = [replace(piece, left=piece.left - columns.start, right=piece.right - columns.start)
                  for piece in group.pieces]
        part = Group(pieces, group.word, group.labels)
        part.owner = group.owner[rows, columns]
        line = replace(self, ink=self.ink[rows, columns], labels=self.labels[rows, columns],
                       baseline=self.baseline[columns] - rows.start, groups=[part])
        return line, part

    def baseline_at(self, x: float) -> float:
        """Row of the writing line at a column."""
        return float(self.baseline[int(np.clip(x, 0, len(self.baseline) - 1))])


def cut_line(ink: np.ndarray, text: str, found: list[Found], stroke: float, font: BaseFont,
             vowel_marks: bool = False, language: str = "ar") -> Line:
    """Match the strokes of a line with its letters, and cut connected letters apart.

    `vowel_marks` tells that the line has harakat, which are not in the text and must not be learned.
    """
    solid = (ink > INK).astype(np.uint8)
    _, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    # Dirt far from the writing must not make the letters seem wider.
    width = min(ink.shape[1], 1.15 * (max(f.right for f in found) - min(f.left for f in found)))
    pitch = width / max(1.0, sum(c != " " for c in text) + 0.7 * (text.count(" ") + 1))
    line = Line(ink, labels, stats, find_baseline(ink, pitch), pitch, stroke, groups_on_paper(text, found, language))
    # Thin pens draw dots as dashes that are wide compared with the stroke.
    pen = max(stroke, 0.12 * pitch)
    speck, small = small_strokes(line, pen)
    if vowel_marks:
        small |= floating_strokes(line, pen)
    match_strokes(line, small)
    if language == "ur":
        release_arms(line, small)
    leave_out_neighbours(line)
    release_loose_strokes(line, small, vowel_marks)
    dots = small & ~speck
    dot_size = MAX_DOT * pen if vowel_marks else None
    for group in line.groups:
        if group.labels:
            cut_group(line, group, font)
    give_marks(line, dots, pen, dot_size)
    if language == "ur":
        attach_arms(line)
    else:
        attach_upper_strokes(line, small, near=vowel_marks)
    line.groups = [group for group in line.groups if group.labels]
    return line


def groups_on_paper(text: str, found: list[Found], language: str = "ar") -> list[Group]:
    """The connected groups of the text, from the right edge of the paper to the left."""
    groups, start = [], 0
    for number, word in enumerate(text.split(" ")):
        rank = {place: i for i, place in enumerate(order_on_paper(word))}
        placed, position = [], 0
        for letters in split_groups(word, language):
            first, pieces = position, []
            for letter in letters:
                own = found[start + position:start + position + len(letter.text)]
                pieces.append(Piece(letter, float(np.mean([f.centre for f in own])), min(f.certainty for f in own)))
                position += len(letter.text)
            placed.append((rank[first], Group(pieces, number)))
        groups += [group for _, group in sorted(placed, key=lambda p: p[0])]
        start += len(word) + 1
    return groups


def find_baseline(ink: np.ndarray, pitch: float) -> np.ndarray:
    """Follow the densest row in a sliding window, then smooth it into a gentle curve."""
    height, width = ink.shape
    dense = cv2.blur(ink.astype(np.float32), (int(5 * pitch) | 1, 1), borderType=cv2.BORDER_CONSTANT)
    dense = cv2.GaussianBlur(dense, (0, 0), sigmaX=0.1, sigmaY=max(1.0, pitch / 14))
    columns = np.arange(0, width, max(4, int(pitch)))
    rows = dense[:, columns] / (dense[:, columns].max() + 1e-6)
    # Dynamic programming keeps the baseline from jumping between strokes.
    y = np.arange(height)
    jump = 0.6 * ((y[:, None] - y[None]) / (0.35 * pitch)) ** 2
    total, back = rows[:, 0].copy(), []
    for k in range(1, len(columns)):
        options = total[None] - jump
        back.append(options.argmax(1))
        total = options.max(1) + rows[:, k]
    path = [int(total.argmax())]
    for step in reversed(back):
        path.append(int(step[path[-1]]))
    degree = min(3, len(columns) - 1)
    curve = np.polyval(np.polyfit(columns, path[::-1], degree), np.arange(width))
    return np.clip(curve, 0, height - 1)


def small_strokes(line: Line, pen: float) -> tuple[np.ndarray, np.ndarray]:
    """Which strokes are only dirt, and which are too small to be a letter body (dirt included)."""
    _, _, width, height, area = line.stats.T
    longest = max(5.2 * pen, 0.6 * line.pitch)
    small = (np.maximum(width, height) < max(5.2 * line.stroke, 0.6 * line.pitch)) & (area < 2.5 * pen * longest)
    darkest = np.zeros(len(line.stats), np.float32)
    np.maximum.at(darkest, line.labels.ravel(), line.ink.ravel())
    # A paler or tinier blot than any pen dot would otherwise take the place of a real dot.
    speck = (area < 0.4 * line.stroke ** 2) | (darkest < 0.6)
    small[0] = speck[0] = False  # the paper
    return speck, small | speck


def floating_strokes(line: Line, pen: float) -> np.ndarray:
    """Short strokes above or below the letters: harakat, dots and hamzas."""
    left, top, width, height, area = line.stats.T
    row = line.baseline[np.clip(left + width // 2, 0, len(line.baseline) - 1)]
    floats = (top > row + 0.15 * line.pitch) | (top + height < row - 0.3 * line.pitch)
    floats &= (np.maximum(width, height) < 1.1 * line.pitch) & (area < 2.5 * pen * line.pitch)
    floats[0] = False  # the paper
    return floats


def is_tiny(group: Group) -> bool:
    """Punctuation and the lone hamza can be as small as a dot."""
    text = group.pieces[0].letter.text
    return len(group.pieces) == 1 and (text == "ء" or not text[0].isalnum())


def match_strokes(line: Line, small: np.ndarray) -> None:
    """Give each group its strokes, both in right-to-left order (dynamic programming)."""
    left, _, width, _, _ = line.stats.T
    middle = left + width / 2
    bodies = sorted((c for c in range(1, len(line.stats)) if not small[c]), key=lambda c: -middle[c])
    groups = line.groups
    wanted = [(min(p.centre for p in g.pieces) - 0.5 * line.pitch, max(p.centre for p in g.pieces) + 0.5 * line.pitch)
              for g in groups]

    def mismatch(strokes, some_groups):
        low, high = min(wanted[g][0] for g in some_groups), max(wanted[g][1] for g in some_groups)
        start, end = min(left[c] for c in strokes), max(left[c] + width[c] for c in strokes)
        return (abs(start - low) + abs(end - high)) / line.pitch * 0.5

    n, m = len(bodies), len(groups)
    best = np.full((n + 1, m + 1), np.inf)
    best[0, 0] = 0
    steps = {}
    for i in range(n + 1):
        for j in range(m + 1):
            moves = []
            if i < n:
                moves.append((1, 0, 1.6))  # a stroke that belongs to nothing
            if j < m:
                moves.append((0, 1, 0.4 if is_tiny(groups[j]) else 2.2))  # a group that is not there
            if i < n and j < m:
                moves += [(k, 1, mismatch(bodies[i:i + k], [j]) + 0.7 * (k - 1)) for k in range(1, min(4, n - i) + 1)]
                moves += [(1, k, mismatch([bodies[i]], range(j, j + k)) + 0.8 * (k - 1))
                          for k in range(2, min(4, m - j) + 1)]
            for di, dj, cost in moves:
                if best[i, j] + cost < best[i + di, j + dj]:
                    best[i + di, j + dj] = best[i, j] + cost
                    steps[i + di, j + dj] = (di, dj, cost)
    i, j = n, m
    while (i, j) != (0, 0):
        di, dj, cost = steps[i, j]
        i, j = i - di, j - dj
        # Groups that touch each other (dj > 1) are left out: their ink cannot be separated safely.
        if di and dj == 1 and cost < 2.5:
            groups[j].labels = bodies[i:i + di]
    match_tiny_groups(line, small, middle)


def match_tiny_groups(line: Line, small: np.ndarray, middle: np.ndarray) -> None:
    """Look for punctuation and lone hamzas among the small strokes."""
    centre_y = line.stats[:, 1] + line.stats[:, 3] / 2
    for group in line.groups:
        if group.labels or not is_tiny(group):
            continue
        centre = group.pieces[0].centre
        near = [c for c in np.flatnonzero(small) if abs(middle[c] - centre) < 0.6 * line.pitch
                and centre_y[c] > line.baseline_at(middle[c]) - 0.9 * line.pitch]
        if near:
            pick = int(min(near, key=lambda c: abs(middle[c] - centre)))
            group.labels = [pick]
            small[pick] = False


def leave_out_neighbours(line: Line) -> None:
    """Take a stroke that stands apart from the rest of its group out of the group.

    On a page that is read without its text, the reader overlooks commas and dashes. They would be
    learned as a part of the letter beside them.
    """
    left, _, width, _, area = line.stats.T
    for group in line.groups:
        together = sorted(group.labels, key=lambda c: -area[c])[:1]
        others = group.labels[:]
        for c in together:  # grows while strokes that touch it are found
            others = [o for o in others if o not in together]
            together += [o for o in others if max(left[o] - left[c] - width[c], left[c] - left[o] - width[o])
                         < 1.5 * line.stroke]
        apart = sum(area[o] for o in group.labels if o not in together)
        # When much is left over, nobody knows which part is the letter.
        group.labels = together if apart < 0.5 * sum(area[c] for c in together) else []


def release_loose_strokes(line: Line, small: np.ndarray, vowel_marks: bool) -> None:
    """A letter body is one stroke. A short loose stroke away from the writing line is a dash-like dot
    or a hamza, except over kaf and tah, whose upper stroke may be loose."""
    for group in line.groups:
        if len(group.labels) < 2 or any(p.letter.text in LOOSE_STROKES for p in group.pieces):
            continue
        main = max(group.labels, key=lambda c: line.stats[c, 4])
        for c in [c for c in group.labels if c != main]:
            x, y, width, height, area = line.stats[c]
            row = line.baseline_at(x + width / 2)
            floats = y > row + 0.15 * line.pitch or y + height < row - 0.3 * line.pitch
            # With harakat, a fatha beside a letter is likelier than a letter in two parts.
            if (floats or vowel_marks) and max(width, height) < 1.1 * line.pitch and area < 0.5 * line.stats[main, 4]:
                small[c] = True
                group.labels.remove(c)


def release_arms(line: Line, small: np.ndarray) -> None:
    """Take the loose arm of an Urdu kaf or gaf out of the group beside it, which it often leans over."""
    for group in line.groups:
        if len(group.labels) < 2 or any(p.letter.text in LOOSE_STROKES for p in group.pieces):
            continue
        main = max(group.labels, key=lambda c: line.stats[c, 3])
        for c in [c for c in group.labels if c != main]:
            x, y, width, height, _ = line.stats[c]
            if y + height < line.baseline_at(x + width / 2) - 0.6 * line.pitch and max(width, height) < 1.5 * line.pitch:
                small[c] = True
                group.labels.remove(c)


# ---------- cutting a group ----------
def cut_group(line: Line, group: Group, font: BaseFont) -> None:
    """Choose the columns where the pen joins one letter to the next (dynamic programming)."""
    whole = mask = np.isin(line.labels, group.labels)
    tail = tail_below(whole, line.stroke) if group.pieces[-1].letter.turns_back else None
    if tail is not None:
        mask = whole & ~tail  # a cut from top to bottom would give the tail to the letters above it
    columns = np.flatnonzero(mask.any(0))
    left, right = int(columns[0]), int(columns[-1]) + 1
    pieces = group.pieces
    pieces[0].right, pieces[-1].left = right, left
    if len(pieces) == 1:
        group.owner = whole.astype(np.uint8)
        return
    xs = np.arange(left, right)
    ink_cost = cost_of_cutting(mask[:, left:right], line.baseline[left:right], line.stroke)
    peaks = spread_inside([p.centre for p in pieces], left, right)
    # Usual proportions of the letters, scaled to the width of this group.
    share = np.array([font.mask(p.letter)[0].shape[1] for p in pieces], float)
    share *= len(xs) / share.sum()

    def width_cost(k, widths):
        return 0.5 * np.log(np.maximum(widths, 1) / share[k]) ** 2

    size = xs[None] - xs[:, None]  # width of a letter: size[this cut, the cut before it]
    legal = size >= max(2, int(line.stroke))
    total, back = None, []
    for k in range(len(pieces) - 1):
        target = (peaks[k] + peaks[k + 1]) / 2
        room = max(0.5 * line.pitch, (peaks[k] - peaks[k + 1]) / 2)
        cost = ink_cost + 0.9 * (np.abs(xs - target) / room) ** 2
        if k == 0:
            total = np.where(right - xs >= line.stroke, cost + width_cost(0, right - xs), np.inf)
        else:
            options = np.where(legal, total[None] + width_cost(k, size), np.inf)
            back.append(options.argmin(1))
            total = options.min(1) + cost
    total = np.where(xs - left >= line.stroke, total + width_cost(len(pieces) - 1, xs - left), np.inf)
    x = int(np.argmin(total))
    if not np.isfinite(total[x]):
        group.labels = []
        return
    for k in range(len(pieces) - 2, -1, -1):
        pieces[k].left = pieces[k + 1].right = left + x
        pieces[k].left_cost = pieces[k + 1].right_cost = float(ink_cost[x])
        if k:
            x = int(back[k - 1][x])
    owner = share_strokes(mask, pieces, line.baseline)
    if tail is not None:
        owner[tail] = len(pieces)
    group.owner = owner


def tail_below(mask: np.ndarray, stroke: float) -> np.ndarray | None:
    """The stroke of a last ے that runs back under its word, or None if it does not run apart from the other ink."""
    columns = np.flatnonzero(mask.any(0))
    lowest = [runs_of(np.flatnonzero(mask[:, x])) if mask[:, x].any() else [] for x in range(columns[0], columns[-1] + 1)]
    best, start = [], 0
    while start < len(lowest):
        path = []
        if len(lowest[start]) > 1:
            for runs in lowest[start:]:
                run = runs[-1] if runs else None
                if run is None or len(run) > 2.5 * stroke:
                    break
                if path and (run[0] > path[-1][-1] + 1 or run[-1] < path[-1][0] - 1):
                    break
                path.append(run)
        if len(path) > len(best):
            best, first = path, start
        start += max(1, len(path))
    if len(best) < 3 * stroke:
        return None
    tail = np.zeros_like(mask)
    for x, run in enumerate(best, start=columns[0] + first):
        tail[run, x] = True
    return tail


def cost_of_cutting(body: np.ndarray, baseline: np.ndarray, stroke: float) -> np.ndarray:
    """Per column: letters join in one thin stroke, on or just above the writing line."""
    thickness = body.sum(0)
    strokes = (np.diff(np.pad(body.astype(np.int8), ((1, 0), (0, 0))), axis=0) == 1).sum(0)
    below = ((body * np.arange(body.shape[0])[:, None]).sum(0) / np.maximum(thickness, 1) - baseline) / stroke
    cost = 0.6 * np.maximum(0, thickness / stroke - 1.2) + 0.3 * (strokes > 1) + 0.12 * np.abs(below)
    # Thin ink below the writing line is the bottom of a bowl (ya, nun), not a joint.
    cost += 0.5 * np.maximum(0, below - 0.7)
    cost[thickness == 0] = 0.3
    return cost


def spread_inside(peaks: list[float], left: int, right: int) -> np.ndarray:
    """The reader's peaks can lie outside the stroke; then squeeze them in evenly."""
    peaks = np.array(peaks)
    if peaks[0] <= right and peaks[-1] >= left and np.all(np.diff(peaks) < 0):
        return peaks
    margin = 0.1 * (right - left)
    if peaks.min() == peaks.max():
        return np.linspace(right - margin, left + margin, len(peaks))
    return np.interp(peaks, [peaks.min(), peaks.max()], [left + margin, right - margin])


def share_strokes(mask: np.ndarray, pieces: list[Piece], baseline: np.ndarray) -> np.ndarray:
    """Decide which letter owns each pixel after snipping only the joining strokes.

    A straight cut from top to bottom would slice the arm of a kaf that hangs over the next letter.
    Snipping the joint and following what stays connected keeps such arms whole.
    """
    snipped = mask.astype(np.uint8)
    joints = []
    for k, piece in enumerate(pieces[:-1]):
        rows = np.flatnonzero(mask[:, piece.left])
        if len(rows):
            joint = min(runs_of(rows), key=lambda run: abs(run.mean() - baseline[piece.left]))
            snipped[joint, piece.left] = 0
            joints.append((k, piece.left, joint))
    columns = np.arange(mask.shape[1])
    by_column = np.zeros(mask.shape[1], np.uint8)
    for k, piece in enumerate(pieces):
        by_column[(columns >= piece.left) & (columns < piece.right)] = k + 1
    owner = np.where(mask, by_column[None], 0).astype(np.uint8)
    # 4-connectivity, so that the one-pixel snip really separates the two sides.
    count, parts = cv2.connectedComponents(snipped, connectivity=4)
    touching = [set() for _ in range(count)]
    for k, x, joint in joints:
        for part in np.unique(parts[joint, x - 1]) if x else []:
            touching[part].add(k + 1)
        for part in np.unique(parts[joint, min(x + 1, mask.shape[1] - 1)]):
            touching[part].add(k)
    for part in range(1, count):
        if len(touching[part]) == 1:
            owner[parts == part] = touching[part].pop() + 1
        elif touching[part]:
            # A loop that one snip cannot open: both neighbours of that joint are badly cut.
            for k, _, _ in joints:
                if {k, k + 1} <= touching[part]:
                    pieces[k].left_cost += 1.0
                    pieces[k + 1].right_cost += 1.0
    return owner


def runs_of(rows: np.ndarray) -> list[np.ndarray]:
    """Split sorted row numbers into runs without gaps."""
    return np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1)


# ---------- dots and loose strokes ----------
def give_marks(line: Line, dots: np.ndarray, pen: float, dot_size: float | None = None) -> None:
    """Give each dot or hamza to the nearest letter that needs one on that side.

    With `dot_size`, for lines with harakat, a longer stroke is not taken for dots written as a dash.
    """
    limits = {"1": 1, "2": 2, "3": 3, "hamza": 1, "madda": 2, "tah": 2, "hook": 1}
    owners = [(g, k) for g in line.groups if g.labels for k, p in enumerate(g.pieces) if p.letter.mark]
    pieces = [g.pieces[k] for g, k in owners]
    spans = [span(g.owner == k + 1) for g, k in owners] if dot_size else []
    pairs = []
    for c in np.flatnonzero(dots):
        x = line.stats[c, 0] + line.stats[c, 2] / 2
        below = line.stats[c, 1] + line.stats[c, 3] / 2 - line.baseline_at(x)
        if not -MARK_ABOVE * line.pitch < below < MARK_BELOW * line.pitch:
            continue  # a piece of the line above or below
        for number, piece in enumerate(pieces):
            side = piece.letter.mark[0]
            if (side == "above" and below > 2.5 * line.stroke) or (side == "below" and below < -line.stroke):
                continue
            outside = max(0, piece.left - x, x - piece.right)
            distance = outside + 0.35 * abs(x - (piece.left + piece.right) / 2)
            away = 0.0
            if dot_size:
                if piece.letter.mark[1] in "123" and max(line.stats[c, 2:4]) > dot_size:
                    continue
                # Harakat stand further from the letter than its own dots or hamza.
                top, bottom = line.stats[c, 1], line.stats[c, 1] + line.stats[c, 3]
                away = max(0, spans[number][0] - bottom, top - spans[number][1])
            pairs.append((distance + away, distance, number, int(c)))
    used = set()
    for _, distance, number, c in sorted(pairs):
        piece = pieces[number]
        if c not in used and distance <= line.pitch and len(piece.marks) < limits[piece.letter.mark[1]]:
            piece.marks.append(c)
            used.add(c)
    for piece in pieces:
        too_few = dot_size and len(piece.marks) < int(piece.letter.mark[1] if piece.letter.mark[1] in "123" else 1)
        if piece.marks and (too_few or not marks_are_complete(line, piece, pen)):
            piece.marks = []
    dots[list(used)] = False


def span(mask: np.ndarray) -> tuple[int, int]:
    """First and last row of the marked pixels."""
    rows = np.flatnonzero(mask.any(1))
    return (int(rows[0]), int(rows[-1])) if len(rows) else (0, len(mask))


def marks_are_complete(line: Line, piece: Piece, pen: float) -> bool:
    """Two or three dots may be joined into a dash, but one small dot means that others were missed."""
    size = [max(line.stats[c, 2:4]) / pen for c in piece.marks]
    kind = piece.letter.mark[1]
    if kind == "1":
        return size[0] < 3.5
    if kind == "2":
        return len(size) == 2 or size[0] >= 2.0
    if kind == "3":
        return len(size) == 3 or sum(size) >= 3.0
    if kind == "hamza":
        # A hamza bends. A flat dash would turn أ into آ, an upright one looks like a dot.
        ys, xs = np.nonzero(line.labels == piece.marks[0])
        narrow = min(cv2.minAreaRect(np.stack([xs, ys], 1).astype(np.float32))[1]) + 1
        if np.ptp(ys) < 0.55 * np.ptp(xs) or narrow < 2.0 * pen:
            return False
    return size[0] >= 1.6  # a hamza or madda is a small stroke, not a dot


def has_arm(letter: Letter) -> bool:
    """A kaf at the end of a word is written without the long arm."""
    return letter.text in LOOSE_STROKES and (letter.text != "ك" or letter.joined_left)


def attach_arms(line: Line) -> None:
    """Give each free slanted stroke above the writing to the kaf, gaf or tah whose top is nearest to its lower end.

    Urdu has many more of them than Arabic, and they often start well to the right of their letter.
    """
    claimed = {c for g in line.groups for c in g.labels} | {c for g in line.groups for p in g.pieces for c in p.marks}
    tops = []
    for group in line.groups:
        for k, piece in enumerate(group.pieces):
            rows, columns = np.nonzero(group.owner == k + 1)
            if piece.letter.text in LOOSE_STROKES and len(rows):
                tops.append((group, k, rows.min(), columns[rows.argmin()]))
    for c in range(1, len(line.stats)):
        x, y, width, height, _ = line.stats[c]
        if c in claimed or not 2.5 * line.stroke <= max(width, height) < 2 * line.pitch or not tops:
            continue

        def distance(top, x=x, bottom=y + height):
            return np.hypot(top[3] - x, top[2] - bottom)

        group, k, row, _ = nearest = min(tops, key=distance)
        if distance(nearest) < 0.8 * line.pitch and y < row + line.stroke:
            group.owner = np.where(line.labels == c, k + 1, group.owner)
            group.labels.append(c)


def attach_upper_strokes(line: Line, small: np.ndarray, near: bool = False) -> None:
    """A stroke that nothing claimed, right above a kaf or tah, is the missing part of that letter.

    With `near` a flat stroke must almost touch the letter, because it could also be a haraka.
    """
    claimed = {c for g in line.groups for c in g.labels} | {c for g in line.groups for p in g.pieces for c in p.marks}
    places = [(g, k, p) for g in line.groups if g.labels
              for k, p in enumerate(g.pieces) if p.letter.text in LOOSE_STROKES]
    for c in range(1, len(line.stats)):
        x, y, width, height, area = line.stats[c]
        if c in claimed or width >= 2.5 * line.pitch or area < 0.4 * line.stroke ** 2:
            continue
        if small[c] and y + height / 2 > line.baseline_at(x + width / 2) - 2.5 * line.stroke:
            continue
        for group, k, piece in places:
            reach = 3 * line.stroke
            top = span(group.owner == k + 1)[0]
            touches = top - (y + height) <= line.stroke
            if near and not (has_arm(piece.letter) and (touches or height > 0.5 * line.pitch)):
                continue
            if near and y >= top:
                continue  # it stands beside the letter, such as the shadda of the letter before
            if min(x + width, piece.right + reach) - max(x, piece.left - reach) > 0.5 * width:
                group.owner = np.where(line.labels == c, k + 1, group.owner)
                group.labels.append(c)
                break
