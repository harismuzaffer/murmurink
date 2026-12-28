"""Letters missing from the page: a base font redrawn with the writer's pen, size and slant."""
import cv2
import numpy as np
import uharfbuzz as hb

ZWJ = "\u200d"
SCALE = 0.25   # font units to working pixels (1000 units per em -> 250 px)


def skeletonize(mask):
    """Zhang-Suen thinning: peel the shape until one-pixel lines remain."""
    image = np.pad(mask.astype(np.uint8), 1)
    while True:
        before = image.copy()
        for first in (True, False):
            # Neighbours clockwise from north.
            n = [np.roll(image, s, (0, 1)) for s in ((1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1))]
            total = sum(n)
            turns = sum((n[i] == 0) & (n[(i + 1) % 8] == 1) for i in range(8))
            a = n[0] * n[2] * n[4] if first else n[0] * n[2] * n[6]
            b = n[2] * n[4] * n[6] if first else n[0] * n[4] * n[6]
            image[(image == 1) & (total >= 2) & (total <= 6) & (turns == 1) & (a == 0) & (b == 0)] = 0
        if (image == before).all():
            return image[1:-1, 1:-1] > 0


def fill_pinholes(mask, limit=250):
    """Overlapping font outlines leave small false holes; real letter holes are much larger."""
    _, labels, stats, _ = cv2.connectedComponentsWithStats(1 - mask, connectivity=4)
    small = stats[:, 4] < limit
    return np.where(small[labels], 1, mask).astype(np.uint8)


class BaseFont:
    def __init__(self, path):
        self.font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
        self.widths = {}
        self.upem = self.font.face.upem
        self.pens = hb.DrawFuncs()
        self.pens.set_move_to_func(lambda x, y, c: c.append([(x, y)]))
        self.pens.set_line_to_func(lambda x, y, c: c[-1].append((x, y)))
        self.pens.set_quadratic_to_func(self._quadratic)
        self.pens.set_cubic_to_func(self._cubic)
        self.pens.set_close_path_func(lambda c: None)

    @staticmethod
    def _quadratic(x1, y1, x, y, contours):
        x0, y0 = contours[-1][-1]
        for t in np.linspace(0.125, 1, 8):
            contours[-1].append(((1 - t) ** 2 * x0 + 2 * t * (1 - t) * x1 + t * t * x,
                                 (1 - t) ** 2 * y0 + 2 * t * (1 - t) * y1 + t * t * y))

    @staticmethod
    def _cubic(x1, y1, x2, y2, x, y, contours):
        x0, y0 = contours[-1][-1]
        for t in np.linspace(0.1, 1, 10):
            a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
            contours[-1].append((a * x0 + b * x1 + c * x2 + d * x, a * y0 + b * y1 + c * y2 + d * y))

    def width(self, letter):
        """Relative ink width of a letter, used to judge where letters should be cut."""
        if letter not in self.widths:
            self.widths[letter] = self.draw(letter.text, letter.joined_right, letter.joined_left)[0].shape[1]
        return self.widths[letter]

    def draw(self, text, joined_right=False, joined_left=False):
        """Return (mask, baseline row) of a letter in the requested joining form."""
        buffer = hb.Buffer()
        buffer.add_str((ZWJ if joined_right else "") + text + (ZWJ if joined_left else ""))
        buffer.guess_segment_properties()
        hb.shape(self.font, buffer)
        contours, pen_x = [], 0
        for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions):
            glyph = []
            self.font.draw_glyph(info.codepoint, self.pens, glyph)
            contours += [np.array(c) + (pen_x + pos.x_offset, pos.y_offset) for c in glyph if len(c) > 2]
            pen_x += pos.x_advance
        if not contours:
            return np.zeros((1, 1), np.uint8), 0
        k = SCALE * 1000 / self.upem
        points = [np.round(c * (k, -k)).astype(np.int32) for c in contours]
        low = np.min([p.min(0) for p in points], 0) - 3
        high = np.max([p.max(0) for p in points], 0) + 4
        winding = np.zeros((high - low)[::-1], np.int16)
        for p in points:
            layer = np.zeros(winding.shape, np.uint8)
            cv2.fillPoly(layer, [p - low], 1)
            winding += layer.astype(np.int16) * int(np.sign(cv2.contourArea(p.astype(np.float32), oriented=True)))
        return fill_pinholes((winding != 0).astype(np.uint8)), int(-low[1])


def redraw(mask, baseline, scale_x, scale_y, slant, stroke):
    """Thin the font glyph to its centre line, reshape it, and stroke it with the writer's pen width."""
    bones = skeletonize(mask > 0)
    ys, xs = np.nonzero(bones)
    if len(ys) == 0:
        return None
    up = (baseline - ys) * scale_y
    across = xs * scale_x + up * slant
    pad = stroke + 3
    x, y = across - across.min() + pad, up.max() - up + pad
    # Draw at 4x so the resized edge is as soft as scanned ink.
    big = np.zeros((int((y.max() + pad) * 4) + 1, int((x.max() + pad) * 4) + 1), np.uint8)
    index = -np.ones(mask.shape, int)
    index[ys, xs] = np.arange(len(ys))
    points = np.round(np.stack([x, y], 1) * 4).astype(int)
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        ny, nx = ys + dy, np.clip(xs + dx, 0, mask.shape[1] - 1)
        ok = ny < mask.shape[0]
        for a, b in zip(np.flatnonzero(ok), index[ny[ok], nx[ok]]):
            if b >= 0:
                cv2.line(big, tuple(map(int, points[a])), tuple(map(int, points[b])), 255, max(1, int(round(stroke * 4))))
    # Dots shrink to one lonely pixel, which no line reaches.
    around = cv2.filter2D(bones.astype(np.uint8), -1, np.ones((3, 3), np.uint8), borderType=cv2.BORDER_CONSTANT)[ys, xs]
    for p in points[around <= 1]:
        cv2.circle(big, tuple(map(int, p)), max(1, int(stroke * 2.4)), 255, -1)
    small = cv2.resize(big, (big.shape[1] // 4, big.shape[0] // 4), interpolation=cv2.INTER_AREA)
    return small.astype(np.float32) / 255, float(up.max() + pad)
