"""Drawing exists twice, in Python and in JavaScript (web/engine/ink/). Both must give the same ink."""
import base64
import gzip
import json
import random
import subprocess
import sys
import unicodedata
import zlib
from pathlib import Path

import cv2
import numpy as np
import pytest

from murmurink.handwriting import imitation
from murmurink.handwriting.english.drawing import clean as clean_english
from murmurink.handwriting.letters import clean, runs_left_to_right
from murmurink.server.inker import MAX_WORD, is_writable
from made_hand import made_english_hand, made_hand

HERE = Path(__file__).parent
PROJECT = HERE.parents[1]
sys.path.insert(0, str(PROJECT / "browser"))
import build_page_data  # noqa: E402  (found by the line above)

MARKS = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652"
LETTERS = "ابتثجحخدذرزسشصضطظعغفقكلمنهويىةءأإآؤئٱ"
URDU_LETTERS = "ابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوہۂۃھیےۓءأآؤئكيىهةإٱ"  # with those that Arabic keys type
ENGLISH_LETTERS = "etaoinshrdlucmfwypvbgkjqxzETAOINSHR"
ENGLISH_WORDS = [
    "", " ", "a", "Murmurink", "the", "The", "thing", "queen", "don't", "don’t", "“Well,”", "2026", "12:30", "(brackets)", "a—b", "café", "naïve", "ﬁne", "½",
    "e\u0301", "x\u00a0y", "\u200d", "😀", "ok😀", "محمد", "aم", "...", "-", "a" * 60, "a" * 61, "&", "£5", "Straße", "µ", "ª"]
ODD_WORDS = [
    "", " ", "a", "Murmurink", "محمدx", "😀", "٢٠٢٦ً", "(نَصٌّ)", "«نصّ»،", "كـــتَاب", "َكتب", "هَٰذَا", "ﷲِ", "ﷺ", "ءَ", "ىً", "12:30", "٣٫١٤", "1.5.",
    "ا" * 60, "ا" * 61, "لَلَلَلَلَلَلَ", "شَّ" * 20, "پاکستان", "کتاب", "علی", "ﻼ", "بّّّ", "بًٌٍَُِّْ", "!!!", "...", "-", "كِتَابًا", "هُدًى", "ّ", "\u200d", "½", "②",
    "بيت✅", "ب\u0301", "\u0e3f", "ـ", "لآ", "أٱ", "(2026)", "نص\u2067", "؟!", "&", "طويل" * 15]


def node(script: str, *arguments: str, given=None):
    """What a script of this folder prints."""
    result = subprocess.run(["node", str(HERE / script), *arguments], input=json.dumps(given), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def made_up_words(chance: random.Random, count: int, letters_known: str = LETTERS) -> list[str]:
    """Words of any letters, half of them with harakat."""
    words = []
    if letters_known == ENGLISH_LETTERS:
        return ["".join(chance.choices(letters_known, k=chance.randint(1, 9))) + chance.choice(["", "", ",", ".", "!", "7"]) for _ in range(count)]
    for number in range(count):
        letters = chance.choices(letters_known, k=chance.randint(1, 9))
        if number % 2:
            letters = [c + "".join(chance.choices(MARKS, k=chance.choice([0, 1, 1, 2]))) for c in letters]
        words.append("".join(letters) + chance.choice(["", "", "", "،", ".", "؟", "٥"]))
    return words


def picture(png: bytes) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)


def by_python(hand, word: str, seed: int, language: str = "ar"):
    """What the server answers: ink, or None for a word that it does not draw."""
    if not 1 <= len(word) <= MAX_WORD or any(c.isspace() for c in word) or not is_writable(word, language):
        return None
    try:
        return hand.draw_word(word, seed)
    except (ValueError, IndexError):  # the second: a letter with so many marks that no place is left. The server shows both in a font.
        return None


@pytest.mark.parametrize(("number", "language"), [(0, "ar"), (1, "ar"), (2, "ar"), (3, "ar"), (4, "ur"), (5, "ur"), (6, "ur"),
                                                  (7, "en"), (8, "en"), (9, "en"), (10, "en")])
def test_the_same_ink(tmp_path, number, language):
    (made_english_hand(number) if language == "en" else made_hand(number, language)).save(tmp_path)
    hand = imitation.load(tmp_path)
    chance = random.Random(number)
    letters = {"ar": LETTERS, "ur": URDU_LETTERS, "en": ENGLISH_LETTERS}[language]
    odd = ENGLISH_WORDS if language == "en" else ODD_WORDS + ["محمد", "في"]
    jobs = [(word, chance.randrange(4)) for word in made_up_words(chance, 120, letters) + odd]
    pixels = different = 0
    for (word, seed), got in zip(jobs, node("ink.mjs", "draw", str(tmp_path), given=jobs), strict=True):
        ink = by_python(hand, word, seed, language)
        assert (ink is None) == (got is None), word
        if ink is None:
            continue
        assert (got["width"], got["height"]) == (ink.width, ink.height), word
        assert (got["baseline"], got["advance"]) == pytest.approx((ink.baseline, ink.advance), abs=1e-6), word
        mine, theirs = picture(base64.b64decode(got["png"])), picture(ink.png)
        assert (mine[:, :, :3] == theirs[:, :, :3]).all()
        off = np.abs(mine[:, :, 3].astype(int) - theirs[:, :, 3])
        assert off.max() <= 1, word  # of 255 steps; both sides round, and the last digits differ
        pixels, different = pixels + off.size, different + (off > 0).sum()
    assert different < 0.001 * pixels


def test_the_packed_letters_are_those_of_the_font():
    kept = json.loads(gzip.decompress((build_page_data.TARGET / "letters.bin").read_bytes()))
    assert kept == build_page_data.letters_file(), "run: uv run python browser/build_page_data.py"


def test_numbers_like_python():
    texts = ["", "محمد|0", "a|3|stray", "😀"]
    chance = random.Random(4)
    lists = [([chance.gauss(0, 9) for _ in range(size)], percent) for size in (1, 2, 5, 40, 129) for percent in (10, 35, 50, 65, 80)]
    got_numbers, got_lists = node("ink.mjs", "numbers", given=[texts, lists])
    for text, got in zip(texts, got_numbers, strict=True):
        rng, other = random.Random(zlib.crc32(text.encode())), random.Random(zlib.crc32(text.encode()))
        assert got[:3] == [rng.random() for _ in range(700)][-3:]
        assert got[3] == pytest.approx(other.gauss(1, 3), rel=1e-14)
    assert got_lists == [float(np.percentile(values, percent)) for values, percent in lists]


def test_characters_like_python():
    """Only characters that both versions of Unicode know: the newest ones may be missing on one side."""
    got = node("ink.mjs", "characters")
    known = [chr(code) for code in range(sys.maxunicode + 1)
             if not 0xD800 <= code < 0xE000 and unicodedata.category(chr(code)) != "Cn"]
    codes = {ord(c) for c in known}

    def same(name, test):
        assert set(got[name]) & codes == {ord(c) for c in known if test(c)}
    same("space", str.isspace)
    same("alnum", str.isalnum)
    same("writable", is_writable)
    same("writableInUrdu", lambda c: is_writable(c, "ur"))
    # The server also writes the Latin letters of other languages, which the browser does not have.
    same("writableInEnglish", lambda c: is_writable(c, "en") and all(ord(k) < 256 or k == "ـ" or not k.isalpha() for k in unicodedata.normalize("NFKC", c)))
    same("unseen", lambda c: not c.isprintable() and not c.isspace())
    same("leftToRight", lambda c: runs_left_to_right(c) and not c.isalpha())
    changed = {0x1171E}  # an Ahom sign that newer versions of Unicode count as another kind
    for name, as_drawn in (("cleaned", clean), ("cleanedInUrdu", lambda c: clean(c, "ur")), ("cleanedInEnglish", clean_english)):
        cleaned = {code: text for code, text in got[name] if code in codes}
        wanted = {ord(c): as_drawn(c) for c in known if as_drawn(c) != c}
        assert cleaned.items() ^ wanted.items() <= {(code, "") for code in changed}


def encoded(array: np.ndarray) -> list:
    return [array.shape[1], array.shape[0], base64.b64encode(array.tobytes()).decode()]


def test_shapes_like_opencv():
    chance = random.Random(6)
    noise = np.random.default_rng(6)
    jobs, wanted = [], []
    for _ in range(150):
        width, height = chance.randint(120, 200), chance.randint(120, 200)
        start, end = ([chance.randint(30, 90) for _ in "xy"] for _ in "ab")
        pen, radius = chance.randint(2, 24), chance.randint(1, 25)
        empty = np.zeros((height, width), np.uint8)
        jobs += [["thickLine", *encoded(empty), start, end, pen], ["disc", *encoded(empty), *start, radius]]
        wanted += [cv2.line(empty.copy(), start, end, 255, pen), cv2.circle(empty.copy(), start, radius, 255, -1)]
        spots = (cv2.GaussianBlur(noise.random((height, width)), (0, 0), 3) > 0.53).astype(np.uint8)
        clearance = chance.randint(1, 6)
        near = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * clearance + 1, 2 * clearance + 1))
        jobs.append(["widened", *encoded(spots), clearance])
        wanted.append(cv2.dilate(spots, near))
        ink = noise.random((height, width)).astype(np.float32)
        wide, slant, shift, tall = map(float, np.float32([chance.uniform(0.9, 1.1), chance.uniform(-0.1, 0.1), 5.3, chance.uniform(0.9, 1.1)]))
        jobs.append(["lean", *encoded(ink), wide, slant, shift, tall, width + 9, height + 3])
        wanted.append(cv2.warpAffine(ink, np.float32([[wide, slant, shift], [0, tall, 0]]), (width + 9, height + 3)))
        small = cv2.resize(spots * 255, (width // 4, height // 4), interpolation=cv2.INTER_AREA)
        jobs.append(["shrink", *encoded(spots * 255), width // 4, height // 4])
        wanted.append(small.astype(np.float32) / 255)
    for job, want, got in zip(jobs, wanted, node("ink.mjs", "shapes", given=jobs), strict=True):
        result = np.frombuffer(base64.b64decode(got), want.dtype).reshape(want.shape)
        allowed = 1e-6 if job[0] == "lean" else 0
        assert np.abs(result.astype(float) - want).max() <= allowed, job[0]


def test_pieces_like_opencv():
    spots = (cv2.GaussianBlur(np.random.default_rng(1).random((90, 140)), (0, 0), 2) > 0.53).astype(np.uint8)
    _, _, stats, middles = cv2.connectedComponentsWithStats(spots)
    got = node("ink.mjs", "shapes", given=[["pieces", *encoded(spots)]])[0]
    found = sorted((piece["size"], piece["x"], piece["y"]) for piece in got)
    assert found == pytest.approx(np.array(sorted((s[4], *m) for s, m in zip(stats[1:], middles[1:]))))
