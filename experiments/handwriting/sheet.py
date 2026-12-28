"""Contact sheet of writers, for picking varied test hands."""
import random
import sys

import cv2
import numpy as np

from khatt_data import load

random.seed(int(sys.argv[1]))
cells = []
for writer in random.sample(range(1, 1001), 18):
    image, _ = load(writer, 1)
    if image is None:
        continue
    image = cv2.resize(image, (620, int(image.shape[0] * 620 / image.shape[1])), interpolation=cv2.INTER_AREA)[:300]
    image = cv2.copyMakeBorder(image, 22, 304 - image.shape[0], 3, 3, cv2.BORDER_CONSTANT, value=230)
    cells.append(cv2.putText(image, str(writer), (5, 16), 0, 0.5, 0))
cells = cells[:len(cells) // 3 * 3]
cv2.imwrite(sys.argv[2], np.vstack([np.hstack(cells[i:i + 3]) for i in range(0, len(cells), 3)]))
