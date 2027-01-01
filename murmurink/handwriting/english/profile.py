"""An English hand that is ready to write, and its saved form."""
import json
import random
import zlib
from pathlib import Path

import cv2
import numpy as np

from murmurink.handwriting import WordInk
from murmurink.handwriting.drawing import trim
from murmurink.handwriting.english.drawing import as_written, draw_word
from murmurink.handwriting.english.reader import LETTERS
from murmurink.handwriting.english.samples import EnglishHand
from murmurink.handwriting.samples import Repair, Sample, group_by_letters

VERSION = 1  # of the saved form of English hands
LARGEST_CHANGE = 2.0  # of a word's height on the line, in standard deviations
SIZES = ("stroke", "line_height", "darkness", "slant", "x_height", "joined", "sway")


class EnglishProfile:
    """One person's English handwriting."""

    language = "en"

    def __init__(self, hand: EnglishHand):
        self.hand = hand
        self.line_height = hand.line_height
        for letter in LETTERS:  # made now, because several new letters in one word would take too long
            hand.options(letter)

    def draw_word(self, word: str, seed: int) -> WordInk:
        """Draw a word. Raises ValueError if it has nothing that can be drawn."""
        drawing = draw_word(self.hand, word, seed)
        drawing.ink = as_written(drawing.ink, self.hand.slant)
        ink, baseline = trim(drawing)
        height, width = ink.shape
        picture = np.empty((height, width, 4), np.uint8)
        picture[:, :, :3] = round(self.hand.darkness)
        picture[:, :, 3] = np.round(ink * 255)
        done, png = cv2.imencode(".png", picture, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not done:
            raise RuntimeError("The word could not be stored as a picture")
        rng = random.Random(zlib.crc32(f"{word}|{seed}|stray".encode()))
        lift = float(np.clip(rng.gauss(0, 1), -LARGEST_CHANGE, LARGEST_CHANGE)) * self.hand.sway
        return WordInk(png.tobytes(), width, height, baseline=float(baseline) + lift,
                       advance=float(width - self.overhang(ink, baseline)))

    def overhang(self, ink: np.ndarray, baseline: float) -> float:
        """Columns by which the top of a leaning last letter reaches over the space after the word.

        The next word leans the same way, so there is room for it.
        """
        top = max(0, int(baseline - self.hand.x_height))
        columns = np.flatnonzero((ink[top:max(top + 1, int(baseline) + 1)] > 0.1).any(0))
        if not len(columns) or self.hand.slant <= 0:
            return 0.0
        return float(min(ink.shape[1] - 1 - columns[-1], self.hand.slant * top))

    def save(self, folder: Path) -> None:
        """Write profile.json and ink.npz. Neither can contain code."""
        hand = self.hand
        samples = [sample for some in hand.samples.values() for sample in some]
        number = {id(sample): i for i, sample in enumerate(samples)}
        profile = {"version": VERSION, "language": self.language, **{name: getattr(hand, name) for name in SIZES},
                   "gaps": hand.gaps,
                   "samples": [{"letters": "".join(s.letters), "base": s.base, "entry": s.entry, "exit": s.exit,
                                "right_pad": s.right_pad, "left_pad": s.left_pad, "cost": s.cost} for s in samples],
                   # A repair may also avoid a letter of the base font, which is not saved and has no number.
                   "repairs": {word: [number[id(s)] for s in repair.samples if id(s) in number]
                               for word, repair in hand.repairs.items()}}
        np.savez_compressed(Path(folder) / "ink.npz",
                            **{str(i): np.round(s.ink * 255).astype(np.uint8) for i, s in enumerate(samples)})
        # numpy's numbers are not JSON; `item` turns them into Python's without losing digits.
        text = json.dumps(profile, ensure_ascii=False, default=lambda number: number.item())
        (Path(folder) / "profile.json").write_text(text, encoding="utf-8")


def load(folder: Path, profile: dict) -> EnglishProfile:
    """Read what `EnglishProfile.save` wrote. `profile` is the content of profile.json."""
    if profile["version"] != VERSION:
        raise ValueError(f"This English handwriting was saved in form {profile['version']}, not {VERSION}")
    samples = []
    with np.load(Path(folder) / "ink.npz", allow_pickle=False) as inks:
        for i, s in enumerate(profile["samples"]):
            entry, exit = (tuple(edge) if edge else None for edge in (s["entry"], s["exit"]))
            samples.append(Sample(tuple(s["letters"]), (inks[str(i)] / 255).astype(np.float32), s["base"], entry, exit,
                                  s["right_pad"], s["left_pad"], s["cost"]))
    hand = EnglishHand(**{name: profile[name] for name in SIZES}, gaps=profile["gaps"])
    hand.samples = {"".join(letters): some for letters, some in group_by_letters(samples).items()}
    hand.repairs = {word: Repair([samples[i] for i in avoided]) for word, avoided in profile["repairs"].items()}
    return EnglishProfile(hand)
