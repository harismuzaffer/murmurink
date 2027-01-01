"""The handwriting method of the app: cut the writer's own letters from a page and join them again."""
import json
import random
import zlib
from pathlib import Path

import cv2
import numpy as np

from murmurink.handwriting import WordInk
from murmurink.handwriting.drawing import draw_word, trim
from murmurink.handwriting.english.profile import EnglishProfile, load as load_english
from murmurink.handwriting.harakat import HarakatPen, has_harakat, without_harakat
from murmurink.handwriting.installed import languages  # noqa: F401  (a part of every handwriting method)
from murmurink.handwriting.letters import Letter
from murmurink.handwriting.samples import Hand, Repair, Sample, group_by_letters

VERSION = 2  # of the saved form

PREPARED = "0123456789٠١٢٣٤٥٦٧٨٩.،؟!:؛()\"-"


class ImitatedHand:
    """One person's handwriting, ready to write any word."""

    def __init__(self, hand: Hand):
        self.hand = hand
        self.language = hand.language
        self.line_height = hand.line_height
        self.harakat = HarakatPen(hand)
        # Made now, because making ten new digits while drawing a number would take too long.
        for character in PREPARED:
            hand.options((Letter(character, False, False),))

    def draw_word(self, word: str, seed: int) -> WordInk:
        """Draw a word. Raises ValueError if it has nothing that can be drawn."""
        drawing = draw_word(self.hand, word, seed)
        ink, baseline = trim(drawing)
        hangs_over = 0  # columns of a mark that reaches over the space after the word
        if has_harakat(word):
            marked, hangs_over = self.harakat.add(drawing, word, seed)
            ink, baseline = trim(marked)
        # The letters stay where they are when their harakat arrive.
        lift, room = self.stray(without_harakat(word), seed)
        height, width = ink.shape
        picture = np.empty((height, width, 4), np.uint8)
        picture[:, :, :3] = round(self.hand.darkness)
        picture[:, :, 3] = np.round(ink * 255)
        done, png = cv2.imencode(".png", picture, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not done:
            raise RuntimeError("The word could not be stored as a picture")
        return WordInk(png.tobytes(), width, height, baseline=float(baseline) + lift,
                       advance=float(width - hangs_over) + room)

    def stray(self, word: str, seed: int) -> tuple[float, float]:
        """How far this word sits off the line, and how much its space differs from the usual one."""
        rng = random.Random(zlib.crc32(f"{word}|{seed}|stray".encode()))
        lift = float(np.clip(rng.gauss(0, self.hand.sway), -2 * self.hand.sway, 2 * self.hand.sway))
        spaces = self.hand.gaps["word"]
        if len(spaces) < 8:
            return lift, 0.0
        low, usual, high = np.percentile(spaces, [20, 50, 80])
        # Only a part of the difference, because words must never seem to join.
        return lift, 0.6 * float(np.clip(rng.uniform(low, high) - usual, -2 * self.hand.stroke, 4 * self.hand.stroke))

    def save(self, folder: Path) -> None:
        """Write profile.json and ink.npz. Neither can contain code."""
        hand = self.hand
        samples = [s for some in hand.samples.values() for s in some]
        number = {id(sample): i for i, sample in enumerate(samples)}
        profile = {
            "version": VERSION, "stroke": hand.stroke, "line_height": hand.line_height, "darkness": hand.darkness,
            "font_size": hand.font_size, "gaps": hand.gaps, "sway": hand.sway,
            "samples": [{"letters": [pack(letter) for letter in s.letters], "base": s.base, "entry": s.entry,
                         "exit": s.exit, "right_pad": s.right_pad, "left_pad": s.left_pad, "cost": s.cost,
                         "from_font": s.from_font}
                        for s in samples],
            "repairs": {word: {"samples": [number[id(s)] for s in repair.samples],
                               "letters": [pack(letter) for letter in repair.letters]}
                        for word, repair in hand.repairs.items()},
        }
        if hand.language != "ar":  # what older versions saved, and still can open, stays as it is
            profile["language"] = hand.language
        inks = {str(i): np.round(s.ink * 255).astype(np.uint8) for i, s in enumerate(samples) if not s.from_font}
        np.savez_compressed(Path(folder) / "ink.npz", **inks)
        # numpy's numbers are not JSON; `item` turns them into Python's without losing digits.
        text = json.dumps(profile, ensure_ascii=False, default=lambda number: number.item())
        (Path(folder) / "profile.json").write_text(text, encoding="utf-8")


def learn(pages, texts, progress, language="ar", writes=None) -> ImitatedHand | EnglishProfile:
    """Learn from greyscale pages and their texts. Raises PageProblem when a page cannot be used.

    `language` is that of the pages; `writes` is what the hand will write, if it is another one (see `learn_hand`).
    """
    if language == "en":
        return learn_english(pages, texts, progress)
    # Imported here, because the reader takes memory and drawing does not need it.
    from murmurink.handwriting.learning import learn_hand
    from murmurink.handwriting.memory import give_back
    try:
        return ImitatedHand(learn_hand(pages, texts, progress, language, writes))
    finally:
        give_back()  # the server keeps running, and should not keep what only learning needed


def learn_english(pages, texts, progress) -> EnglishProfile:
    from murmurink.handwriting.english.learning import learn_hand
    from murmurink.handwriting.memory import give_back
    try:
        return EnglishProfile(learn_hand(pages, texts, progress))
    finally:
        give_back()  # as in `learn`


def load(folder: Path) -> ImitatedHand | EnglishProfile:
    """Read a profile written by `ImitatedHand.save` or `EnglishProfile.save`."""
    profile = json.loads((Path(folder) / "profile.json").read_text(encoding="utf-8"))
    if profile.get("language") == "en":
        return load_english(folder, profile)
    if profile["version"] != VERSION:
        raise ValueError(f"This handwriting was saved in form {profile['version']}, not {VERSION}")
    hand = Hand(profile["stroke"], profile["line_height"], profile["darkness"], tuple(profile["font_size"]),
                profile["gaps"], {}, profile["sway"], language=profile.get("language", "ar"))
    samples = []
    with np.load(Path(folder) / "ink.npz", allow_pickle=False) as inks:
        for i, s in enumerate(profile["samples"]):
            letters = tuple(unpack(letter) for letter in s["letters"])
            if s["from_font"]:
                sample = hand.font_sample(letters[0])  # quick to draw again, so its ink is not saved
                sample.cost = s["cost"]
            else:
                sample = Sample(letters, (inks[str(i)] / 255).astype(np.float32), s["base"], as_edge(s["entry"]),
                                as_edge(s["exit"]), s["right_pad"], s["left_pad"], s["cost"])
            samples.append(sample)
    hand.samples = group_by_letters(samples)
    hand.repairs = {word: Repair([samples[i] for i in repair["samples"]], [unpack(one) for one in repair["letters"]])
                    for word, repair in profile["repairs"].items()}
    return ImitatedHand(hand)


def pack(letter: Letter) -> list:
    return [letter.text, letter.joined_right, letter.joined_left]


def unpack(letter: list) -> Letter:
    return Letter(*letter)


def as_edge(edge: list | None) -> tuple[float, float] | None:
    return tuple(edge) if edge else None
