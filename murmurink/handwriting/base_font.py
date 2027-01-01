"""Letters the page does not have: a base font redrawn with the writer's pen width and letter size."""
from pathlib import Path

import cv2
import numpy as np
import uharfbuzz as hb

from murmurink.handwriting.letters import Letter

FONT = Path(__file__).parent / "fonts" / "PlaypenSansArabic.ttf"
JOINER = "\u200d"  # asks the font for a joined form
EM = 250  # working pixels per font size
# Centre line of a joined final ya, from the joint on the right to the end of the bowl (y is up).
# The font draws it as a bare bowl, which without dots is read as a nun: "على" became "علن".
FINAL_YA = [(175, 12), (150, 12), (128, 30), (108, 30), (98, 14), (108, -4), (134, -20), (140, -42), (120, -62),
            (84, -68), (46, -62), (20, -42), (14, -12), (22, 8)]
FINAL_YA_PEN = 18


def removable(first: bool) -> np.ndarray:
    """For each pattern of 8 neighbours (one bit each, clockwise from north): may the pixel be peeled off?"""
    table = np.zeros(256, np.uint8)
    for pattern in range(256):
        n = [pattern >> i & 1 for i in range(8)]
        turns = sum(n[i] == 0 and n[(i + 1) % 8] == 1 for i in range(8))
        north, east, south, west = n[0], n[2], n[4], n[6]
        if first:
            edge = not (north and east and south) and not (east and south and west)
        else:
            edge = not (north and east and west) and not (north and south and west)
        table[pattern] = 2 <= sum(n) <= 6 and turns == 1 and edge
    return table


PEEL = removable(True), removable(False)
NEIGHBOUR_BITS = np.array([[128, 1, 2], [64, 0, 4], [32, 16, 8]], np.float32)


def thin(mask: np.ndarray) -> np.ndarray:
    """Zhang-Suen thinning: peel the shape until one-pixel lines remain."""
    image = mask.astype(np.uint8)
    while True:
        before = cv2.countNonZero(image)
        for table in PEEL:
            patterns = cv2.filter2D(image, cv2.CV_16S, NEIGHBOUR_BITS, borderType=cv2.BORDER_CONSTANT)
            image[cv2.LUT(patterns.astype(np.uint8), table) > 0] = 0
        if cv2.countNonZero(image) == before:
            return image > 0


def fill_pinholes(mask: np.ndarray, limit: int = 800) -> np.ndarray:
    """Overlapping font outlines leave small false holes; in this font they reach 533 pixels, and real
    letter holes start at 1347."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(1 - mask, connectivity=4)
    small = stats[:, 4] < limit
    return np.where(small[labels], 1, mask).astype(np.uint8)


class BaseFont:
    """Shapes of the base font, as pixel masks."""

    def __init__(self, path: Path = FONT):
        self.font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        self.scale = EM / self.font.face.upem
        self.masks = {}
        self.pens = hb.DrawFuncs()
        self.pens.set_move_to_func(lambda x, y, contours: contours.append([(x, y)]))
        self.pens.set_line_to_func(lambda x, y, contours: contours[-1].append((x, y)))
        self.pens.set_quadratic_to_func(add_quadratic)
        self.pens.set_cubic_to_func(add_cubic)
        self.pens.set_close_path_func(lambda contours: None)

    def mask(self, letter: Letter) -> tuple[np.ndarray, int]:
        """The letter's shape and its baseline row. A letter the font lacks gives a single empty pixel."""
        if letter not in self.masks:
            shape = self.fill(self.outline(letter))
            if letter.text in "ىيئی" and letter.joined_right and not letter.joined_left:
                shape = with_final_ya(*shape)
            self.masks[letter] = shape
        return self.masks[letter]

    def body(self, letter: Letter) -> tuple[int, int, int] | None:
        """Width and height of the letter without its dots, and how far it reaches below the baseline."""
        mask, baseline = self.mask(letter)
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        if len(stats) < 2:
            return None
        _, top, width, height, _ = stats[1 + stats[1:, 4].argmax()]
        return int(width), int(height), int(top + height - baseline)

    def outline(self, letter: Letter) -> list[np.ndarray]:
        buffer = hb.Buffer()
        buffer.add_str(JOINER * letter.joined_right + letter.text + JOINER * letter.joined_left)
        buffer.guess_segment_properties()
        hb.shape(self.font, buffer)
        contours, pen = [], 0
        for info, position in zip(buffer.glyph_infos, buffer.glyph_positions):
            if info.codepoint == 0:  # the font has no such character
                continue
            glyph = []
            self.font.draw_glyph(info.codepoint, self.pens, glyph)
            contours += [np.array(c) + (pen + position.x_offset, position.y_offset) for c in glyph if len(c) > 2]
            pen += position.x_advance
        return contours

    def fill(self, contours: list[np.ndarray]) -> tuple[np.ndarray, int]:
        if not contours:
            return np.zeros((1, 1), np.uint8), 0
        points = [np.round(c * (self.scale, -self.scale)).astype(np.int32) for c in contours]
        low = np.min([p.min(0) for p in points], 0) - 3
        high = np.max([p.max(0) for p in points], 0) + 4
        winding = np.zeros((high - low)[::-1], np.int16)
        for p in points:
            layer = np.zeros(winding.shape, np.uint8)
            cv2.fillPoly(layer, [p - low], 1)
            winding += layer.astype(np.int16) * int(np.sign(cv2.contourArea(p.astype(np.float32), oriented=True)))
        return fill_pinholes((winding != 0).astype(np.uint8)), int(-low[1])


def with_final_ya(mask: np.ndarray, baseline: int) -> tuple[np.ndarray, int]:
    """Put the font's dots or hamza on a clearer final ya."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    body = 1 + int(stats[1:, 4].argmax())
    line = np.array(smooth_curve(FINAL_YA)) * (1, -1)
    middle = stats[body, 0] + stats[body, 2] / 2
    line += (middle - (line[:, 0].min() + line[:, 0].max()) / 2, baseline)
    pad = FINAL_YA_PEN * 2
    marks = np.pad(((labels > 0) & (labels != body)).astype(np.uint8), pad)
    cv2.polylines(marks, [np.round(line + pad).astype(np.int32)], False, 1, FINAL_YA_PEN)
    return marks, baseline + pad


def smooth_curve(points: list[tuple[int, int]]) -> list[np.ndarray]:
    """A Catmull-Rom curve through the points."""
    p = np.array([points[0], *points, points[-1]], float)
    curve = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for t in np.linspace(0, 1, 12, endpoint=False):
            bend, twist = 2 * a - 5 * b + 4 * c - d, 3 * b - a - 3 * c + d
            curve.append((2 * b + (c - a) * t + bend * t ** 2 + twist * t ** 3) / 2)
    return [*curve, p[-1]]


def add_quadratic(x1, y1, x, y, contours) -> None:
    x0, y0 = contours[-1][-1]
    for t in np.linspace(0.125, 1, 8):
        a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
        contours[-1].append((a * x0 + b * x1 + c * x, a * y0 + b * y1 + c * y))


def add_cubic(x1, y1, x2, y2, x, y, contours) -> None:
    x0, y0 = contours[-1][-1]
    for t in np.linspace(0.1, 1, 10):
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        contours[-1].append((a * x0 + b * x1 + c * x2 + d * x, a * y0 + b * y1 + c * y2 + d * y))


def redraw(mask: np.ndarray, baseline: int, wide: float, tall: float, stroke: float) -> tuple[np.ndarray, float] | None:
    """Thin a font letter to its centre line, resize it, and draw it again with the writer's pen width."""
    bones = thin(mask)
    ys, xs = np.nonzero(bones)
    if len(ys) == 0:
        return None
    up = (baseline - ys) * tall
    margin = stroke + 3
    x, y = (xs - xs.min()) * wide + margin, up.max() - up + margin
    # Drawn 4 times larger, so that shrinking makes the edge as soft as scanned ink.
    big = np.zeros((int((y.max() + margin) * 4) + 1, int((x.max() + margin) * 4) + 1), np.uint8)
    points = np.round(np.stack([x, y], 1) * 4).astype(int).tolist()
    index = dict(zip(zip(ys.tolist(), xs.tolist()), points))
    for (row, column), start in index.items():
        for step in ((0, 1), (1, 0), (1, 1), (1, -1)):
            end = index.get((row + step[0], column + step[1]))
            if end:
                cv2.line(big, start, end, 255, max(1, round(stroke * 4)))
    # A dot shrinks to one lonely pixel, which no line reaches.
    neighbours = cv2.filter2D(bones.astype(np.uint8), -1, np.ones((3, 3), np.uint8), borderType=cv2.BORDER_CONSTANT)
    for (row, column), centre in index.items():
        if neighbours[row, column] <= 1:
            cv2.circle(big, centre, max(1, int(stroke * 2.4)), 255, -1)
    small = cv2.resize(big, (big.shape[1] // 4, big.shape[0] // 4), interpolation=cv2.INTER_AREA)
    return small.astype(np.float32) / 255, float(up.max() + margin)
