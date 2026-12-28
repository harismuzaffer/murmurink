"""How often is the number of lines guessed right on real pages?"""
import random

import page
from khatt_data import load

random.seed(9)
right, wrong = 0, []
for writer in random.sample(range(1, 1001), 30):
    image, text = load(writer, 2)
    if image is None:
        continue
    count = len(page.line_centres(page.deskew(page.ink_map(image)[0])))
    if count == len(text):
        right += 1
    else:
        wrong.append((writer, count, len(text)))
print("right", right, "wrong (writer, guess, truth)", wrong)
