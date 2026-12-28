"""A writer's hand: pieces of their ink indexed by letter, and the renderer that joins them."""
import random
import re
import zlib
from collections import defaultdict
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from extract import INK
from fallback import BaseFont, redraw
from shaping import Letter, clean, split_paws

MAX_CUT_COST = 1.1      # above this the column is not a clean joining stroke
MAX_VARIANTS = 8
UNTRIED_COST = 1.0       # longer pieces that never came up in the self-check
PRACTICE_LETTERS = "ابتثجحخدذرزسشصضطظعغفقكلمنهويأإؤئ"
LETTER_LOST = -2.5       # certainty below this means the reader does not find the letter
CHECK_TRIES = 4
FONT_COST = 3.0          # how much readability the writer's own ink may lose before the font steps in


@dataclass
class Unit:
    """Ink for one or more joined letters. Rows are relative to `base`, the writing line."""
    ink: np.ndarray
    base: float
    letters: tuple
    entry: tuple | None    # (top, bottom) of the joining stroke at the right edge
    exit: tuple | None     # the same at the left edge
    penalty: float = 0.0
    right_pad: int = 0     # columns of ink (dots) hanging past the joining edge
    left_pad: int = 0
    size: tuple = (0, 0)   # (height, width) of the letter body without dots
    tests: list = field(default_factory=list)   # recogniser certainty each time this unit was tried


class Hand:
    def __init__(self, font_path, whole_units=True, variants=MAX_VARIANTS):
        self.exact = defaultdict(list)
        self.family = defaultdict(list)
        self.marks = defaultdict(list)
        self.sizes = defaultdict(list)
        self.gaps = {"letter": [], "word": []}
        self.font = BaseFont(font_path)
        self.whole_units, self.variants = whole_units, variants
        self.fallback_cache, self.word_cache, self.dotted_cache = {}, {}, {}
        self.exploring = False
        self.letters_drawn, self.font_letters = 0, []   # how often the font had to step in
        self.stroke, self.pitch = 3.0, 20.0
        self.line_shape = (100.0, 60.0)     # height of a written line and its writing line, in pixels

    # ---------- setup ----------
    def add_page(self, lines, stroke):
        self.stroke = stroke
        self.line_shape = tuple(np.median([(l.ink.shape[0], np.median(l.baseline)) for l in lines], 0))
        for line in lines:
            self.measure_gaps(line)
            for group in line.groups:
                if group.ok:
                    self.add_group(line, group)

    def finish(self):
        """Rank the variants of every key and learn how to resize the fallback font."""
        self.fit_font()
        for store in (self.exact, self.family):
            for units in store.values():
                for unit in units:
                    unit.penalty += self.stub_cost(unit)
        for store in (self.exact, self.family):
            for key, units in store.items():
                store[key] = self.typical_first(units)[:self.variants]
        for key, marks in self.marks.items():
            areas = [m[0].sum() for m in marks]
            marks.sort(key=lambda m: abs(m[0].sum() - np.median(areas)))
            self.marks[key] = marks[:self.variants]

    def stub_cost(self, unit):
        """A piece far smaller than its letter should be has probably lost a part to a wrong cut."""
        if len(unit.letters) > 1:
            return 0.0
        letter = unit.letters[0]
        mask, _ = self.font.draw(letter.text, letter.joined_right, letter.joined_left)
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        if len(stats) < 2:
            return 0.0
        body = stats[1 + stats[1:, 4].argmax()]
        wide, tall = self.font_scale
        shrink = [np.log(body[3] * tall / unit.size[0]), np.log(body[2] * wide / unit.size[1])]
        return float(sum(1.5 * max(0.0, s - 0.35) for s in shrink))

    @staticmethod
    def typical_first(units):
        """Unusual size often means a wrong cut, so the median-sized samples come first."""
        width = np.median([u.ink.shape[1] for u in units])
        height = np.median([u.ink.shape[0] for u in units])

        def oddness(u):
            return u.penalty + abs(np.log(u.ink.shape[1] / width)) + abs(np.log(u.ink.shape[0] / height))
        ranked = sorted(units, key=oddness)
        for u in ranked:
            u.penalty = oddness(u)
        return ranked

    def add_group(self, line, group):
        line, group = crop_group(line, group)
        n = len(group.pieces)
        for i in range(n):
            for j in range(i, n if self.whole_units else i + 1):
                first, last = group.pieces[i], group.pieces[j]
                if max(first.cut_cost_right, last.cut_cost_left) > MAX_CUT_COST:
                    continue
                pieces = group.pieces[i:j + 1]
                letters = tuple(p.letter for p in pieces)
                # One wrong letter spoils the whole piece, so the worst letter counts.
                doubt = max(min(4.0, -p.certainty) for p in pieces)
                penalty = 0.3 * (first.cut_cost_right + last.cut_cost_left) + 0.4 * doubt
                if all(self.has_marks(p) for p in pieces):
                    marks = [c for p in pieces for c in p.marks]
                    unit = self.make_unit(line, group, first, last, letters, marks, penalty)
                    if unit:
                        self.exact[letters].append(unit)
                if i == j:
                    detached = first.marks if first.letter.mark else []
                    # A dot fused to the body would carry over to another letter, so skip those.
                    if first.letter.mark and not detached:
                        continue
                    own = [] if first.letter.mark else first.marks
                    unit = self.make_unit(line, group, first, last, letters, own, penalty)
                    if unit:
                        self.family[self.family_key(letters[0])].append(unit)
                        self.store_marks(line, group, first, unit)

    @staticmethod
    def has_marks(piece):
        return piece.letter.mark is None or bool(piece.marks)

    @staticmethod
    def family_key(letter):
        return letter.family, letter.joined_right, letter.joined_left

    def make_unit(self, line, group, first, last, letters, marks, penalty):
        index = [group.pieces.index(p) + 1 for p in (first, last)]
        body = (group.owner >= index[0]) & (group.owner <= index[1])
        keep = body | np.isin(line.labels, marks)
        if not body.any():
            return None
        # A clean joint severs one stroke. Two means the letters are stacked (as in a tall lam-meem)
        # and a stub of the neighbour is still attached; such letters are only usable together.
        others = (group.owner > 0) & ~body
        if last.letter.joined_left and severed(body, others, last.cut_left, last.cut_left - 1) > 1:
            return None
        if first.letter.joined_right and severed(body, others, first.cut_right - 1, first.cut_right) > 1:
            return None
        ys, xs = np.nonzero(keep)
        ys_body = np.nonzero(body)[0]
        top, bottom = max(0, ys.min() - 2), ys.max() + 3
        left_edge = last.cut_left if last.letter.joined_left else max(0, xs[body[ys, xs]].min() - 2)
        right_edge = first.cut_right if first.letter.joined_right else xs[body[ys, xs]].max() + 3
        left, right = min(left_edge, xs.min()), max(right_edge, xs.max() + 1)
        # Take the soft rim around the kept strokes, but not ink of neighbouring strokes.
        rim = cv2.dilate(keep.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
        rim &= (line.labels == 0) | keep
        if first.letter.joined_right:
            rim[:, right_edge:] &= keep[:, right_edge:]
        if last.letter.joined_left:
            rim[:, :left_edge] &= keep[:, :left_edge]
        ink = np.where(rim, line.ink, 0)[top:bottom, left:right].astype(np.float32)
        base = float(line.baseline[int(np.clip((left_edge + right_edge) / 2, 0, len(line.baseline) - 1))]) - top
        unit = Unit(ink, base, letters, None, None, penalty, right - right_edge, left_edge - left,
                    size=(ys_body.max() - ys_body.min() + 1, right_edge - left_edge))
        if last.letter.joined_left:
            unit.exit = self.edge(body[top:bottom, left_edge + 1:left_edge + 3], base)
        if first.letter.joined_right:
            unit.entry = self.edge(body[top:bottom, right_edge - 2:right_edge], base)
        if (last.letter.joined_left and not unit.exit) or (first.letter.joined_right and not unit.entry):
            return None
        # A steep stroke at the cut looks like a tall wall and cannot be joined to anything.
        if any(edge and edge[1] - edge[0] > 2.2 * self.stroke for edge in (unit.entry, unit.exit)):
            return None
        return unit

    @staticmethod
    def edge(columns, base):
        """Top and bottom of the joining stroke: the run of ink nearest the writing line."""
        rows = np.flatnonzero(columns.any(1))
        if len(rows) == 0:
            return None
        runs = np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1)
        run = min(runs, key=lambda r: abs(r.mean() - base))
        return float(run[0]), float(run[-1] + 1)

    def store_marks(self, line, group, piece, unit):
        letter = piece.letter
        body = group.owner == group.pieces.index(piece) + 1
        ys, xs = np.nonzero(body)
        if len(letter.text) == 1:
            self.sizes[letter].append((ys.max() - ys.min() + 1, xs.max() - xs.min() + 1))
        if not letter.mark or not piece.marks:
            return
        mask = np.isin(line.labels, piece.marks)
        my, mx = np.nonzero(mask)
        t, l = max(0, my.min() - 2), max(0, mx.min() - 2)
        rim = (cv2.dilate(mask.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & ((line.labels == 0) | mask)
        ink = np.where(rim, line.ink, 0)[t:my.max() + 3, l:mx.max() + 3].astype(np.float32)
        side, kind = letter.mark
        # Distance between the mark and the body edge facing it, and sideways offset from its middle.
        gap = ys.min() - my.max() if side == "above" else my.min() - ys.max()
        self.marks[kind].append((ink, float(gap), float(mx.mean() - (xs.min() + xs.max()) / 2), side))

    def measure_gaps(self, line):
        for a, b in zip(line.groups, line.groups[1:]):
            if a.ok and b.ok:
                left = max(0, min(b.pieces[-1].cut_left, a.pieces[-1].cut_left) - 2)
                window = line.labels[:, left:max(a.pieces[0].cut_right, b.pieces[0].cut_right) + 2]
                gap = profile_gap(np.isin(window, a.labels), np.isin(window, b.labels), self.stroke)
                if gap is not None:
                    self.gaps["letter" if a.word == b.word else "word"].append(gap)

    def gap(self, kind, rng):
        values = self.gaps[kind]
        if len(values) < 4:
            return self.stroke * (1.0 if kind == "letter" else 6.0)
        low, high = np.percentile(values, [35, 65])
        return rng.uniform(low, high)

    def fit_font(self):
        """Median size ratio between the writer's letters and the same letters in the base font."""
        tall, wide = [], []
        for letter, sizes in self.sizes.items():
            mask, _ = self.font.draw(letter.text, letter.joined_right, letter.joined_left)
            _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
            if len(stats) < 2:
                continue
            body = stats[1 + stats[1:, 4].argmax()]
            h, w = np.median(sizes, 0)
            tall.append(h / body[3])
            wide.append(w / body[2])
        self.font_scale = (float(np.median(wide)), float(np.median(tall))) if tall else (0.3, 0.3)

    def self_check(self, reader, lines=80, words_per_line=8):
        """Write practice lines, read them back, and demote pieces the recogniser cannot read.

        Practice words are random letters. In real words the recogniser guesses from context and
        would accept a kaf that looks like a lam. Pieces that were tried least go first.
        """
        rng = random.Random(1)
        self.exploring = True
        # Chance alone would leave rare forms, such as a lone dad, untested.
        targets = letter_forms() + [k for k in self.exact if len(k) > 1]
        for number in range(lines):
            untried = [k for k in targets if any(not u.tests for u, _ in self.candidates(k))]
            aimed = rng.sample(untried, min(len(untried), words_per_line * 3 // 4))
            words = [self.word_around(key, rng) for key in aimed]
            words += [self.practice_word(rng) for _ in range(words_per_line - len(words))]
            text = " ".join(words)
            used = []
            x_shape, placed = None, []
            for word in text.split():
                ink, base, units = self.compose_word(word, rng)
                used.append(units)
                x = 0 if x_shape is None else next_x(x_shape, ink, base, self.gap("word", rng), self.stroke)
                x_shape = (ink, x, base)
                placed.append(x_shape)
            spans, _ = reader.align(paste(placed)[0], text)
            position = 0
            for units in used:
                for unit in units:
                    length = sum(len(l.text) for l in unit.letters)
                    scores = [max(-6.0, c) for *_, c in spans[position:position + length]]
                    unit.tests.append(min(scores))
                    position += length
                position += 1
        self.exploring = False
        for store in (self.exact, self.family):
            for units in store.values():
                for unit in units:
                    if unit.tests:
                        unit.penalty += 1.0 * -float(np.mean(unit.tests))
                    else:
                        unit.penalty += UNTRIED_COST
        for unit in [*self.dotted_cache.values(), *self.fallback_cache.values()]:
            if unit and unit.tests:
                unit.penalty += 1.0 * -float(np.mean(unit.tests))
        self.word_cache.clear()

    @staticmethod
    def word_around(letters, rng):
        """A practice word that contains this run of letters in the same joining forms."""
        text = "".join(l.text for l in letters)
        if letters[0].joined_right:
            text = rng.choice("بسعفمل") + text
        if letters[-1].joined_left:
            text += rng.choice("بسعفمن")
        return text

    def practice_word(self, rng):
        """Three to five random letters; rarely tried letter forms are repeated by chance alone."""
        word = "".join(rng.choice(PRACTICE_LETTERS) for _ in range(rng.randint(3, 5)))
        return word + rng.choice(["", "", "", "ة", "ى", "لا"])

    # ---------- drawing ----------
    def candidates(self, letters):
        """Ways to draw these letters as one piece, cheapest first."""
        found = [(u, u.penalty) for u in self.exact.get(letters, [])]
        if len(letters) == 1 and len(found) < 2:
            letter = letters[0]
            for body in self.family.get(self.family_key(letter), []):
                key = (id(body), letter)
                if key not in self.dotted_cache:
                    unit = self.with_marks(body, letter)
                    # A copy keeps its own test results, apart from the shared body.
                    self.dotted_cache[key] = replace(unit, letters=(letter,), tests=[]) if unit else None
                unit = self.dotted_cache[key]
                if unit:
                    found.append((unit, unit.penalty + 0.8))
        if len(letters) == 1:
            # Always on offer: a readable font letter beats the writer's own but unreadable one.
            unit = self.from_font(letters[0])
            found.append((unit, unit.penalty + FONT_COST))
        return found

    def with_marks(self, body, letter):
        """Put this letter's dots on a dotless body from the same family."""
        if not letter.mark:
            return body
        side, kind = letter.mark
        marks = [m for m in self.marks.get(kind, []) if m[3] == side] or self.marks.get(kind)
        if not marks:
            return None
        # crc32 is stable between runs, unlike hash().
        ink, gap, shift, _ = marks[zlib.crc32(letter.text.encode()) % min(3, len(marks))]
        gap = float(np.clip(gap, 0.5 * self.stroke, 2 * self.stroke))
        ys, xs = np.nonzero(body.ink > INK)
        h, w = ink.shape
        x = int(round((xs.min() + xs.max()) / 2 + np.clip(shift, -2 * self.stroke, 2 * self.stroke) - w / 2))
        y = int(round(ys.min() - gap - h + 2)) if side == "above" else int(round(ys.max() + gap - 2))
        up, left = max(0, -y), max(0, -x)
        down, right = max(0, y + h - body.ink.shape[0]), max(0, x + w - body.ink.shape[1])
        canvas = np.pad(body.ink, ((up, down), (left, right)))
        spot = canvas[y + up:y + up + h, x + left:x + left + w]
        np.maximum(spot, ink, out=spot)

        def move(edge):
            return (edge[0] + up, edge[1] + up) if edge else None
        return Unit(canvas, body.base + up, (letter,), move(body.entry), move(body.exit), body.penalty,
                    body.right_pad + right, body.left_pad + left)

    def from_font(self, letter):
        if letter not in self.fallback_cache:
            mask, base = self.font.draw(letter.text, letter.joined_right, letter.joined_left)
            drawn = redraw(mask, base, *self.font_scale, 0.0, self.stroke)
            if drawn is None:
                drawn = (np.zeros((3, int(self.stroke * 3)), np.float32), 1.0)
            ink, base = drawn
            solid = ink > 0.5
            unit = Unit(ink, base, (letter,), None, None, 0.0)
            # Joints sit on the writing line; higher parts such as the arm of a kaf may reach further out.
            band = solid[max(0, int(base - 2.5 * self.stroke)):int(base + 1.5 * self.stroke)]
            columns = np.flatnonzero(band.any(0))
            if letter.joined_right and len(columns):
                cut = columns[-1] - int(self.stroke / 2)
                unit.right_pad = self.trim(unit, solid, cut, base, side="right")
            if letter.joined_left and len(columns):
                cut = columns[0] + int(self.stroke / 2)
                unit.left_pad = self.trim(unit, solid, cut, base, side="left")
            self.fallback_cache[letter] = unit
        return self.fallback_cache[letter]

    def trim(self, unit, solid, cut, base, side):
        """Open the rounded pen end at a joint. Returns how many columns hang past it."""
        near = slice(max(0, int(base - 3 * self.stroke)), int(base + 2 * self.stroke))
        if side == "right":
            unit.entry = self.edge(solid[:, cut - 2:cut], base)
            unit.ink[near, cut:] = 0
            return unit.ink.shape[1] - cut
        unit.exit = self.edge(solid[:, cut:cut + 2], base)
        unit.ink[near, :cut] = 0
        return cut

    def choose_units(self, letters, rng, avoid=None):
        """Cheapest cover of the group: few joins, typical samples, matching stroke heights.

        `avoid` adds cost to pieces (by id) or to the writer's own ink for some letters.
        """
        avoid = avoid or {}
        n = len(letters)
        best = [[] for _ in range(n + 1)]          # entries: (cost, unit, previous entry)
        best[0] = [(0.0, None, None)]
        for start in range(n):
            if not best[start]:
                continue
            for end in range(start + 1, n + 1):
                for unit, penalty in self.candidates(tuple(letters[start:end])):
                    own = 1.0 + penalty + rng.uniform(0, 0.5) + avoid.get(id(unit), 0.0)
                    if avoid and unit is not self.fallback_cache.get(unit.letters[0]):
                        own += max(avoid.get(letter, 0.0) for letter in unit.letters)
                    if self.exploring:
                        own = 1.0 + 1.5 * len(unit.tests) + 0.5 * penalty
                    options = [(c + own + self.join_cost(p, unit), unit, (c, p, b)) for c, p, b in best[start]]
                    best[end].append(min(options, key=lambda t: t[0]))
            for end in range(start + 1, n + 1):
                best[end] = sorted(best[end], key=lambda t: t[0])[:6]
        cost, unit, previous = best[n][0]
        chain = []
        while unit is not None:
            chain.append(unit)
            _, unit, previous = previous
        return chain[::-1]

    def join_cost(self, a, b):
        if a is None or a.exit is None or b.entry is None:
            return 0.0
        rise = (sum(a.exit) / 2 - a.base) - (sum(b.entry) / 2 - b.base)
        thick = (a.exit[1] - a.exit[0]) - (b.entry[1] - b.entry[0])
        return 0.25 * abs(rise) / self.stroke + 0.3 * abs(thick) / self.stroke

    def draw_group(self, letters, rng, avoid):
        """Return (ink, base) for one connected group."""
        units = self.choose_units(letters, rng, avoid)
        placed, x, previous = [], 0, None
        for unit in units:
            ink, base = self.bend_to(previous, unit)
            placed.append((ink, x - (ink.shape[1] - unit.right_pad), base))
            x -= ink.shape[1] - unit.right_pad - unit.left_pad
            previous = unit
        return *paste(placed), units

    def bend_to(self, previous, unit):
        """Slide and taper the start of a piece so its joining stroke continues the previous one."""
        if previous is None or previous.exit is None or unit.entry is None:
            return unit.ink, unit.base
        target = [e - previous.base + unit.base for e in previous.exit]
        h, w = unit.ink.shape
        edge = w - unit.right_pad
        distance = np.clip(edge - 1 - np.arange(w), 0, None).astype(np.float32)
        blend = np.clip(1 - distance / max(2.0 * self.stroke, 0.5 * edge), 0, 1)
        blend = blend * blend * (3 - 2 * blend)
        near = np.clip(1 - distance / (2.5 * self.stroke), 0, 1)
        shift = sum(target) / 2 - sum(unit.entry) / 2
        ratio = np.clip((target[1] - target[0]) / max(1.0, unit.entry[1] - unit.entry[0]), 0.6, 1.6)
        middle = sum(unit.entry) / 2
        # Extra rows above and below, or tails that move down would be cut off flat.
        pad = int(abs(shift) + self.stroke) + 2
        ink = np.pad(unit.ink, ((pad, pad), (0, 0)))
        h, middle = h + 2 * pad, middle + pad
        ys = np.arange(h, dtype=np.float32)[:, None]
        scale = 1 + (ratio - 1) * near
        map_y = (ys - middle - shift * blend) / scale + middle
        map_x = np.broadcast_to(np.arange(w, dtype=np.float32), (h, w)).copy()
        return cv2.remap(ink, map_x, map_y.astype(np.float32), cv2.INTER_LINEAR, borderValue=0), unit.base + pad

    def draw_word(self, word, occurrence=0):
        """Return (ink, base). The same word and occurrence always give the same drawing."""
        key = (word, occurrence % 4)
        if key not in self.word_cache:
            rng = random.Random(zlib.crc32(f"{word}|{key[1]}".encode()))
            self.word_cache[key] = self.compose_word(word, rng)
        ink, base, units = self.word_cache[key]
        self.letters_drawn += sum(len(u.letters) for u in units)
        self.font_letters += [u.letters[0] for u in units if u is self.fallback_cache.get(u.letters[0])]
        return ink, base

    def check_word(self, reader, word, occurrence=0):
        """Read a word back and redraw it until every letter is there. Returns (passed, tries).

        Takes tens of milliseconds, so it runs at setup or beside the live drawing, never inside it.
        """
        key = (word, occurrence % 4)
        avoid, best = {}, None
        for attempt in range(1, CHECK_TRIES + 1):
            rng = random.Random(zlib.crc32(f"{word}|{key[1]}".encode()))
            ink, base, units = self.compose_word(word, rng, avoid)
            # Numbers are stored flipped, but the reader wants the normal order.
            certainty = [c for *_, c in reader.align(as_line(ink, base, *self.line_shape), word)[0]]
            worst = min(certainty)
            if best is None or worst > best[0]:
                best = (worst, ink, base, units)
            if worst > LETTER_LOST or any(c.isdigit() for c in word):
                break
            position = 0
            for unit in units:
                length = sum(len(l.text) for l in unit.letters)
                if min(certainty[position:position + length], default=0.0) <= LETTER_LOST:
                    # Early tries look for another sample of the writer, the last one takes the font.
                    avoid[id(unit)] = avoid.get(id(unit), 0) + 4.0
                    if attempt == CHECK_TRIES - 1:
                        avoid.update({letter: 9.0 for letter in unit.letters})
                position += length
        self.word_cache[key] = best[1:]
        return best[0] > LETTER_LOST, attempt

    def check_text(self, reader, text):
        """Check every word of a text as it will be drawn by `draw_lines`. Returns the list of results."""
        seen, results = defaultdict(int), []
        for word in clean(text).split():
            if (word, seen[word] % 4) not in self.word_cache:
                results.append(self.check_word(reader, word, seen[word]))
            seen[word] += 1
        return results

    def compose_word(self, word, rng, avoid=None):
        """Return (ink, base, units used in reading order)."""
        placed, used = [], []
        # Numbers read left to right, but groups are placed right to left.
        word = re.sub(r"\d+(?:[.,:/٫٬]\d+)*", lambda run: run.group()[::-1], word)
        # The opening bracket is the right-hand one here, so its shape is mirrored.
        word = word.translate(str.maketrans("()[]«»", ")(][»«"))
        for letters in split_paws(word):
            ink, base, units = self.draw_group(letters, rng, avoid or {})
            used += units
            x = next_x(placed[-1], ink, base, self.gap("letter", rng), self.stroke) if placed else 0
            if placed and not letters[0].text[0].isalnum() and letters[0].text != "ء":
                # Punctuation must not slide under the tail of the letter before it.
                x = min(x, placed[-1][1] - ink.shape[1])
            placed.append((ink, x, base))
        return *paste(placed), used

    def draw_lines(self, text, width, pitch_y):
        """Lay out text right to left and wrap it. Returns one ink image."""
        rows, row, seen = [], [], defaultdict(int)
        x, last = width - 4, None
        rng = random.Random(7)
        for word in clean(text).split():
            ink, base = self.draw_word(word, seen[word])
            seen[word] += 1
            gap = self.gap("word", rng)
            left = x - ink.shape[1] if last is None else next_x(last, ink, base, gap, self.stroke)
            if last is not None and not (word[0].isalnum() and previous_word[-1].isalnum()):
                # Quotes and commas hang high or low, so the next word must not slide past them.
                left = min(left, int(last[1] - ink.shape[1] - self.stroke))
            previous_word = word
            if left < 2 and row:
                rows.append(row)
                row, last = [], None
                left = width - 4 - ink.shape[1]
            row.append((ink, left, base))
            last = (ink, left, base)
        rows.append(row)
        canvas = np.zeros((int(pitch_y * (len(rows) + 1)), width), np.float32)
        for number, row in enumerate(rows):
            for ink, left, base in row:
                blit(canvas, ink, left, int(round(pitch_y * (number + 0.9) - base)))
        return canvas


def as_line(ink, base, height, line_base):
    """Put a word on an empty line of normal height and enough width.

    The reader was trained on whole lines and stretches short pictures, which distorts single words.
    Returns the picture; the word stays at the right edge.
    """
    up = max(0, int(line_base - base))
    down = max(0, int(height - up - ink.shape[0]))
    ink = np.pad(ink, ((up, down), (6, 6)))
    return np.pad(ink, ((0, 0), (max(0, int(2.8 * ink.shape[0]) - ink.shape[1]), 0)))


def severed(body, others, inside, outside):
    """Number of strokes that cross from this piece into its neighbour at the cut."""
    if not (0 <= min(inside, outside) and max(inside, outside) < body.shape[1]):
        return 0
    crossing = body[:, inside] & others[:, outside]
    return int((np.diff(np.pad(crossing.astype(np.int8), (1, 0))) == 1).sum())


def letter_forms():
    """Every letter in every joining form, as one-letter keys."""
    forms = set()
    for text in [*PRACTICE_LETTERS, "ة", "ى", "ء", "لا", "لأ", "لإ"]:
        for word in (text, "ب" + text, text + "ب", "ب" + text + "ب"):
            forms.update((letter,) for group in split_paws(word) for letter in group if letter.text == text)
    return sorted(forms, key=str)


def crop_group(line, group):
    """Same data limited to the columns this group uses, so mask work stays cheap."""
    wanted = np.zeros(line.labels.max() + 1, bool)
    wanted[group.labels + [c for p in group.pieces for c in p.marks]] = True
    columns = np.flatnonzero(wanted[line.labels].any(0))
    a, b = max(0, columns[0] - 4), columns[-1] + 5
    pieces = [replace(p, cut_right=p.cut_right - a, cut_left=p.cut_left - a) for p in group.pieces]
    view = replace(line, ink=line.ink[:, a:b], labels=line.labels[:, a:b], baseline=line.baseline[a:b])
    return view, replace(group, pieces=pieces, owner=group.owner[:, a:b])


def profile_gap(right_mask, left_mask, stroke):
    """Smallest sideways distance between two shapes, looking a little up and down."""
    kernel = np.ones((int(3 * stroke) | 1, 1), np.uint8)
    right = cv2.dilate(right_mask.astype(np.uint8), kernel) > 0
    rows = right.any(1) & left_mask.any(1)
    if not rows.any():
        return None
    right_edge = right[rows].argmax(1)
    left_edge = left_mask.shape[1] - 1 - left_mask[rows][:, ::-1].argmax(1)
    return float((right_edge - left_edge).min())


def next_x(previous, ink, base, gap, stroke):
    """Left column for `ink` so it sits `gap` pixels to the left of the previous shape."""
    prev_ink, prev_x, prev_base = previous
    top = int(max(prev_base, base)) + 1
    height = top + int(max(prev_ink.shape[0] - prev_base, ink.shape[0] - base)) + 2
    a = np.zeros((height, prev_ink.shape[1]), bool)
    b = np.zeros((height, ink.shape[1]), bool)
    ya, yb = int(top - prev_base), int(top - base)
    a[ya:ya + prev_ink.shape[0]] = prev_ink > INK
    b[yb:yb + ink.shape[0]] = ink > INK
    distance = profile_gap(a, b, stroke)
    if distance is None:
        return int(round(prev_x - gap - ink.shape[1]))
    x = prev_x + distance - gap          # b placed with its left column at x
    # Letters may tuck under each other, but never by more than half of the smaller one.
    limit = prev_x - ink.shape[1] + 0.5 * min(ink.shape[1], prev_ink.shape[1])
    return int(round(min(x, limit)))


def paste(placed):
    """Merge (ink, x, base) pieces into one image; returns (ink, base)."""
    left = min(x for _, x, _ in placed)
    right = max(x + ink.shape[1] for ink, x, _ in placed)
    base = max(int(round(b)) for _, _, b in placed)
    below = max(ink.shape[0] - int(round(b)) for ink, _, b in placed)
    canvas = np.zeros((base + below, right - left), np.float32)
    for ink, x, b in placed:
        blit(canvas, ink, x - left, base - int(round(b)))
    return canvas, float(base)


def blit(canvas, ink, x, y):
    t, l = max(0, -y), max(0, -x)
    b, r = min(ink.shape[0], canvas.shape[0] - y), min(ink.shape[1], canvas.shape[1] - x)
    if b > t and r > l:
        spot = canvas[y + t:y + b, x + l:x + r]
        np.maximum(spot, ink[t:b, l:r], out=spot)
