"""Handwritings for the ink tests, made from the app's base font, so that no real person's writing is needed."""
import random

import cv2
import numpy as np

from murmurink.handwriting.drawing import draw_word
from murmurink.handwriting.english import samples as english
from murmurink.handwriting.english.drawing import draw_word as draw_english
from murmurink.handwriting.english.profile import EnglishProfile
from murmurink.handwriting.english.reader import LETTERS as ENGLISH_LETTERS
from murmurink.handwriting.imitation import ImitatedHand
from murmurink.handwriting.letters import every_form
from murmurink.handwriting.samples import Hand, Repair, Sample

RUNS = "محمد سلام كتاب بيت على لا الشمس يكتب صديق جميل ثم نحن في الله ينتظر مدرسة تفاحة".split()
URDU_RUNS = "پاکستان ہے گھر ٹوپی چھوٹی لڑکی میں نہیں بہت کتابیں یہ گاڑی".split()
ENGLISH_RUNS = "th the he ing er qu an it ed ly ch ou".split()


def made_hand(number: int, language: str = "ar") -> ImitatedHand:
    """A handwriting with letters and runs of its own, joints that do not fit, wide gaps and repairs."""
    chance = random.Random(number)
    stroke = chance.uniform(2.5, 7)
    size = chance.uniform(0.2, 0.5), chance.uniform(0.2, 0.45)
    gaps = {"letter": [chance.gauss(3, 4) for _ in range(chance.choice([2, 40]))],
            "word": [chance.gauss(22, 9) for _ in range(chance.choice([3, 60]))]}
    hand = Hand(stroke, size[1] * 420, chance.uniform(40, 130), size, gaps, {}, sway=chance.uniform(0, 5), language=language)
    own = [change(hand.font_sample(letter), chance) for letter in chance.choices(every_form(language), k=150)]
    own += [change(as_run(hand, word), chance) for word in (RUNS if language == "ar" else URDU_RUNS) for _ in range(2) if as_run(hand, word)]
    own += [hand.font_sample(letter) for letter in every_form(language)[::9]]
    for sample in own:
        hand.samples.setdefault(sample.letters, []).append(sample)
    hand.repairs["محمد"] = Repair(own[:3], [own[4].letters[0]])
    hand.repairs["في"] = Repair(chance.sample(own, 20), [letter for sample in chance.sample(own, 9) for letter in sample.letters])
    return ImitatedHand(hand)


def made_english_hand(number: int) -> EnglishProfile:
    """The same for English: letters and runs of its own, joints that do not fit, and samples to avoid."""
    chance = random.Random(number)
    gaps = {"letter": [chance.gauss(3, 4) for _ in range(chance.choice([2, 40]))],
            "word": [chance.gauss(22, 9) for _ in range(chance.choice([3, 60]))]}

    def empty() -> english.EnglishHand:
        return english.EnglishHand(stroke, 90, chance.uniform(40, 130), chance.choice([-0.2, 0, 0.35, 0.8]), x_height, gaps,
                                   chance.uniform(0, 1), chance.uniform(0, 5))
    stroke, x_height = chance.uniform(2.5, 7), chance.uniform(18, 45)
    hand, tidy = empty(), empty()
    own = [change(hand.font_sample(letter), chance) for letter in chance.choices(ENGLISH_LETTERS, k=120)]
    for run in ENGLISH_RUNS * 2:
        drawing = draw_english(tidy, run, chance.randrange(9))
        height, width = drawing.ink.shape
        run_sample = Sample(tuple(run), drawing.ink, float(drawing.base), *(chance.choice([None, (height / 2, height / 2 + stroke)]) for _ in "ab"),
                            right_pad=chance.choice([0, 2]), left_pad=chance.choice([0, 3]))
        own.append(change(run_sample, chance))
    for sample in own:
        hand.samples.setdefault("".join(sample.letters), []).append(sample)
    hand.repairs["the"] = Repair([sample for sample in own if "".join(sample.letters) in ("th", "the", "h")])
    return EnglishProfile(hand)


def as_run(hand: Hand, word: str) -> Sample | None:
    """The first letters of a word as one sample, as if they had been cut out of a page together."""
    drawing = draw_word(Hand(hand.stroke, 90, 60, hand.font_size, {"letter": [], "word": []}, {}, font=hand.font, language=hand.language), word, 0)
    letters = tuple(letter for sample in drawing.samples for letter in sample.letters)
    if len(letters) < 2 or any(letter.joined_right != (i > 0) for i, letter in enumerate(letters)):
        return None  # more than one connected group
    return Sample(letters, drawing.ink, drawing.base)


def change(sample: Sample, chance: random.Random) -> Sample:
    """Another picture of the same letters: rougher, a little thicker or thinner, its joints moved."""
    ink = cv2.GaussianBlur(sample.ink, (3, 3), chance.uniform(0.4, 1.2))
    noise = np.random.default_rng(chance.randrange(10 ** 6)).uniform(0.7, 1.15, ink.shape)
    ink = np.round(np.clip(ink * noise, 0, 1) * 255).astype(np.float32) / 255

    def moved(edge):
        if edge is None:
            return None
        top = min(max(0.0, edge[0] + chance.randint(-3, 3)), ink.shape[0] - 1.0)
        return top, min(float(ink.shape[0]), max(top + 1, edge[1] + chance.randint(-3, 3)))
    return Sample(sample.letters, ink, sample.base + chance.uniform(-2, 2), moved(sample.entry), moved(sample.exit),
                  sample.right_pad, sample.left_pad, cost=chance.choice([0.0, 0.1, 0.8, 9.0]))
