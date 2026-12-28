"""Sheet of the letters cut for one writer: font shape on the left, best cut pieces next to it."""
import sys

import cv2
import numpy as np

from demo import build_hand
from recogniser import SmallHTR

writer, out = int(sys.argv[1]), sys.argv[2]
hand = build_hand(writer, [1, 4], SmallHTR(), check=True)
cells = []
for key in sorted((k for k in hand.exact if len(k) == 1), key=lambda k: (k[0].text, k[0].joined_right, k[0].joined_left)):
    letter = key[0]
    model, _ = hand.font.draw(letter.text, letter.joined_right, letter.joined_left)
    cell = np.zeros((110, 420), np.float32)
    x = 4
    images = [cv2.resize(model.astype(np.float32), None, fx=0.35, fy=0.35, interpolation=cv2.INTER_AREA)]
    images += [u.ink for u in sorted(hand.exact[key], key=lambda u: u.penalty)[:4]]
    for image in images:
        k = min(1, 106 / image.shape[0], 78 / image.shape[1])
        image = cv2.resize(image, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        cell[2:2 + image.shape[0], x:x + image.shape[1]] = image
        x += 84
    cell[:, -1] = cell[-1] = 0.4
    cells.append(cell)
while len(cells) % 4:
    cells.append(np.zeros_like(cells[0]))
sheet = np.vstack([np.hstack(cells[i:i + 4]) for i in range(0, len(cells), 4)])
cv2.imwrite(out, (255 - 230 * sheet).astype(np.uint8))
