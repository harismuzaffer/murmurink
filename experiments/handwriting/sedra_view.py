"""Unpack the small photo set and print its text."""
import io
from pathlib import Path

import cv2
import numpy as np
import pyarrow.parquet as pq
from PIL import Image

here = Path(__file__).parent / "data" / "sedra"
table = pq.read_table(here / "test.parquet").to_pylist()
cells = []
for i, row in enumerate(table):
    image = np.array(Image.open(io.BytesIO(row["image"]["bytes"])).convert("L"))
    cv2.imwrite(str(here / f"{i}.png"), image)
    (here / f"{i}.txt").write_text(row["text"])
    print(i, image.shape, repr(row["text"][:160]))
    k = min(480 / image.shape[1], 420 / image.shape[0])
    small = cv2.resize(image, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    small = cv2.copyMakeBorder(small, 0, 424 - small.shape[0], 0, 484 - small.shape[1], cv2.BORDER_CONSTANT, value=255)
    cells.append(cv2.putText(small, str(i), (4, 20), 0, 0.7, 0, 2))
cells = cells[:16]
cv2.imwrite(str(here / "sheet.png"), np.vstack([np.hstack(cells[i:i + 4]) for i in range(0, len(cells) // 4 * 4, 4)]))
