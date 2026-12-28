"""Score generated pages against the same writer's real held-out page.

usage: evaluate.py N_WRITERS MODE[,MODE...] [--source 1,4]
CER: two recognisers read the real page and the generated page of the same text.
Rank: position of the true writer when the page is compared with a gallery of real pages.
"""
import argparse
import random
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

import page
from demo import build_hand
from khatt_data import load
from recogniser import MuharafHTR, SmallHTR, edit_distance
from shaping import clean
from style_score import distance, features

GALLERY_PAGE = 3
QUERY_PAGE = 2


def real_lines(writer, paragraph):
    image, text = load(writer, paragraph)
    if image is None:
        return None
    ink, _ = page.ink_map(image)
    ink = page.deskew(ink)
    return [page.crop(l)[0] for l in page.split_lines(ink, len(text))], text


def pitch_of(lines, text):
    """Pixels per character, from total ink width."""
    return sum(l.shape[1] for l in lines) / max(1, sum(len(t) for t in text))


def page_features(lines, text):
    parts = [features(l, pitch_of(lines, text)) for l in lines]
    return [np.mean([p[k] for p in parts], 0) for k in range(4)]


def bare(text):
    """Letters only: spacing and punctuation are judged by eye, not by CER."""
    return "".join(c for c in clean(text) if c.isalnum())


def cer(reader, lines, text):
    read = [bare(reader.read(l)) for l in lines]
    wanted = [bare(t) for t in text]
    return sum(edit_distance(r, w) for r, w in zip(read, wanted)), sum(map(len, wanted))


def draw_text_lines(hand, text):
    drawn = [page.crop(hand.draw_lines(t, int(len(t) * hand.pitch * 2.5) + 200, 12 * hand.pitch))[0] for t in text]
    return drawn


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("count", type=int)
    parser.add_argument("modes")
    parser.add_argument("--source", default="1,4")
    parser.add_argument("--gallery", type=int, default=150)
    parser.add_argument("--seed", type=int, default=5)
    args = parser.parse_args()
    random.seed(args.seed)
    # These hands were looked at while building, so they would flatter the result.
    seen = {484, 65, 138, 461, 121, 638, 262, 760, 1, 464, 887, 574, 878, 947, 800, 477, 463,
            948, 799, 86, 18, 607, 315, 434, 389}
    writers = [w for w in random.sample(range(1, 1001), 400) if all(load(w, p)[0] is not None for p in (1, 2, 3, 4)) and w not in seen]
    cache = Path(__file__).parent / "data" / f"gallery_{args.seed}_{args.gallery}.npz"
    if not cache.exists():
        found = {str(w): np.concatenate(page_features(*real_lines(w, GALLERY_PAGE))) for w in writers[:args.gallery]}
        np.savez(cache, **found)
    # Feature vectors are stored joined; cut them back into hinge and run-length parts.
    gallery = {int(w): np.split(v, [2304, 2364, 2424]) for w, v in np.load(cache).items()}
    readers = {"khatt-trained": SmallHTR(), "independent": MuharafHTR()}
    errors, ranks = defaultdict(lambda: np.zeros(2)), defaultdict(list)
    per_writer = defaultdict(list)
    seconds, fonts = defaultdict(list), defaultdict(list)

    def score(name, writer, lines, text):
        for key, reader in readers.items():
            counts = cer(reader, lines, text)
            errors[name, key] += counts
            per_writer[name, key].append(round(100 * counts[0] / counts[1], 1))
        query = page_features(lines, text)
        order = sorted(gallery, key=lambda w: distance(query, gallery[w]))
        ranks[name].append(order.index(writer) + 1)

    for writer in writers[:args.count]:
        lines, text = real_lines(writer, QUERY_PAGE)
        score("real", writer, lines, text)
        for mode in args.modes.split(","):
            start = time.time()
            hand = build_hand(writer, [int(p) for p in args.source.split(",")], readers["khatt-trained"], mode.removesuffix("+check"), mode.endswith("+check"))
            seconds[mode, "setup s"].append(time.time() - start)
            if mode.endswith("+check"):
                start = time.time()
                checks = [c for t in text for c in hand.check_text(readers["khatt-trained"], t)]
                seconds[mode, "word check ms/word"].append(1000 * (time.time() - start) / len(checks))
                print("word check", writer, "of", len(checks), "fine at once", sum(n == 1 for _, n in checks),
                      "doubtful at the end", sum(not ok for ok, _ in checks))
            start = time.time()
            drawn = draw_text_lines(hand, text)
            seconds[mode, "draw ms/word"].append(1000 * (time.time() - start) / sum(len(t.split()) for t in text))
            fonts[mode].append((len(hand.font_letters), hand.letters_drawn))
            score(mode, writer, drawn, text)
        print("done", writer, "rank", {k: v[-1] for k, v in ranks.items()},
              "CER", {f"{n}/{k[:5]}": v[-1] for (n, k), v in per_writer.items()}, flush=True)
    for (name, key), (wrong, total) in errors.items():
        print(f"{name:10s} CER {key:14s} {100 * wrong / total:.1f}%")
    for mode, counts in fonts.items():
        used, drawn = np.sum(counts, 0)
        print(f"{mode:10s} font letters {used} of {drawn} ({100 * used / drawn:.1f}%)")
    for name, r in ranks.items():
        r = np.array(r)
        print(f"{name:10s} writer rank of {len(gallery)}: top1 {np.mean(r == 1):.0%} top5 {np.mean(r <= 5):.0%} median {np.median(r):.0f}")
    for key, values in seconds.items():
        print(*key, f"median {np.median(values):.2f} max {max(values):.2f}")
