"""The ready-made styles of the page: small font files that must still have every letter and mark."""
from pathlib import Path

import pytest
from PIL import ImageFont

FONTS = Path(__file__).resolve().parents[2] / "web" / "fonts"
UNKNOWN = "\U000f0000"  # no font has it, so it shows the box for a missing letter
HARAKAT = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670"
ARABIC = "ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي،؛؟٠١٢٣٤٥٦٧٨٩"
URDU = "ٹپچڈڑژکگںھہیےۓۂ۔۰۱۲۳۴۵۶۷۸۹"
ENGLISH = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.,;:!?'\"()-’“”é"
LETTERS = {"amiri": ARABIC + URDU, "noto-nastaliq-urdu": ARABIC + URDU, "aref-ruqaa": ARABIC,
           "caveat": ENGLISH, "homemade-apple": ENGLISH, "mynerve": ENGLISH}


def picture(font, text):
    mask = font.getmask(text)
    return mask.size, bytes(mask)


@pytest.mark.parametrize("name", LETTERS)
def test_every_letter_is_there(name):
    font = ImageFont.truetype(FONTS / f"{name}.woff2", 60)
    missing = picture(font, UNKNOWN)
    assert [letter for letter in LETTERS[name] if picture(font, letter) == missing] == []


@pytest.mark.parametrize("name", ["amiri", "noto-nastaliq-urdu", "aref-ruqaa"])
def test_every_mark_shows_on_every_joining(name):
    font = ImageFont.truetype(FONTS / f"{name}.woff2", 60)
    for word, place in (("ب", 1), ("ببب", 1), ("ببب", 2), ("ببب", 3)):
        marked = {mark: picture(font, word[:place] + mark + word[place:]) for mark in HARAKAT}
        assert len({picture(font, word), *marked.values()}) == len(HARAKAT) + 1, (word, place)


def test_each_font_has_its_licence():
    for name in LETTERS:
        assert list(FONTS.glob(f"{name}.*.txt")), name
