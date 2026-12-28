"""Real page next to generated text for one writer.

usage: demo.py WRITER OUT.png [--source 1,4] [--target 2] [--text "..."] [--mode full|letters|font]
"""
import argparse
import time
from pathlib import Path

import cv2
import numpy as np

import page
from extract import extract_page
from hand import Hand
from khatt_data import load
from recogniser import SmallHTR

FONT = Path(__file__).parent / "data" / "fonts" / "playpen.ttf"


def build_hand(writer, paragraphs, reader, mode="full", check=False):
    hand = Hand(FONT, whole_units=mode == "full", variants=8 if mode == "full" else 1)
    lines_all, greys = [], []
    for paragraph in paragraphs:
        image, text = load(writer, paragraph)
        if image is None:
            continue
        lines, stroke = extract_page(image, text, reader, hand.font)
        hand.add_page(lines, stroke)
        lines_all += lines
        greys.append(page.ink_darkness(image, page.ink_map(image)[0]))
    hand.finish()
    if check and mode != "font":
        hand.self_check(reader)
    if mode == "font":
        hand.exact.clear()
        hand.family.clear()
    hand.ink_grey = float(np.median(greys))
    hand.pitch = float(np.median([l.pitch for l in lines_all]))
    return hand


def line_pitch(image, text):
    ink, _ = page.ink_map(image)
    rows = page.line_centres(page.deskew(ink), len(text))
    return float(np.median(np.diff(rows))) if len(rows) > 1 else image.shape[0]


def label(image, text):
    strip = np.full((26, image.shape[1]), 225, np.uint8)
    cv2.putText(strip, text, (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, 0, 1, cv2.LINE_AA)
    return np.vstack([strip, image])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("writer", type=int)
    parser.add_argument("out")
    parser.add_argument("--source", default="1,4")
    parser.add_argument("--target", type=int, default=2)
    parser.add_argument("--text")
    parser.add_argument("--mode", default="full")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    reader = SmallHTR()
    start = time.time()
    hand = build_hand(args.writer, [int(p) for p in args.source.split(",")], reader, args.mode, args.check)
    setup = time.time() - start
    source, source_text = load(args.writer, int(args.source.split(",")[0]))
    target, target_text = load(args.writer, args.target)
    text = args.text or " ".join(target_text)
    start = time.time()
    drawn = hand.draw_lines(text, target.shape[1], line_pitch(target, target_text))
    print(f"setup {setup:.2f}s, draw {1000 * (time.time() - start):.0f}ms, units {sum(map(len, hand.exact.values()))},"
          f" font scale {hand.font_scale}, stroke {hand.stroke:.1f}, font letters {len(hand.font_letters)} of {hand.letters_drawn}: {''.join(l.text for l in hand.font_letters)}")
    dark = float(np.percentile(target, 1))
    generated = np.clip(250 - drawn * (250 - dark), 0, 255).astype(np.uint8)
    width = target.shape[1]
    source = cv2.copyMakeBorder(source, 0, 0, 0, max(0, width - source.shape[1]), cv2.BORDER_CONSTANT, value=250)[:, :width]
    sheet = np.vstack([label(source, "SOURCE PAGE (real)"),
                       label(target, "HELD-OUT PAGE (real, never shown to the method)"),
                       label(generated, f"GENERATED, same words as held-out page ({args.mode})")])
    cv2.imwrite(args.out, sheet)
    cv2.imwrite(args.out.replace(".png", "_new.png"), generated)
