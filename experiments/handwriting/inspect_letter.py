"""Show every candidate for some words: which piece wins, and why.

usage: inspect_letter.py (12 | 8 | khatt800) OUT.png WORD ...
"""
import random
import sys

import cv2
import numpy as np

import page
from demo import FONT, build_hand
from extract import extract_page
from hand import Hand
from photo_demo import PAGES
from recogniser import SmallHTR, break_into_lines
from shaping import clean, split_paws

number, out, words = sys.argv[1], sys.argv[2], sys.argv[3:]
reader = SmallHTR()
if number.startswith("khatt"):
    hand = build_hand(int(number[5:]), [1, 4], reader, "full", True)
else:
    (top, bottom, left, right), text = PAGES[int(number)]
    gray = cv2.imread(f"data/sedra/{number}.png", 0)[top:bottom, left:right]
    inks = [page.crop(l)[0] for l in page.split_lines(page.deskew(page.ink_map(gray)[0]))]
    hand = Hand(FONT)
    lines, stroke = extract_page(gray, break_into_lines(reader, inks, clean(text)), reader, hand.font)
    hand.add_page(lines, stroke)
    hand.finish()
    hand.self_check(reader)
rows = []
for word in words:
    for letters in split_paws(word):
        for letter in letters:
            row = np.zeros((130, 1500), np.float32)
            x = 5
            for unit, cost in sorted(hand.candidates((letter,)), key=lambda c: c[1]):
                kind = "font" if unit is hand.fallback_cache.get(letter) else "own" if any(unit is u for u in hand.exact[(letter,)]) else "family"
                print(letter.text, letter.joined_right, letter.joined_left, kind, round(cost, 2), [round(t, 1) for t in unit.tests])
                h, w = min(125, unit.ink.shape[0]), min(180, unit.ink.shape[1])
                if x + w < 1500:
                    row[:h, x:x + w] = unit.ink[:h, :w]
                    x += w + 25
            rows.append(row)
        print("chosen", [("".join(l.text for l in u.letters), round(u.penalty, 2)) for u in hand.choose_units(letters, random.Random(0))])
cv2.imwrite(out, (255 - 255 * np.vstack(rows)).clip(0, 255).astype(np.uint8))
