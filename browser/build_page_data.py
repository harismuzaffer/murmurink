"""Pack what drawing and corrections need in the browser: `uv run python browser/build_page_data.py`. No network.

Both files are made from the files that the server uses, so there is nothing to keep in step by hand. Run it again
after a change to `murmurink/fixes/phrases*.txt`, `murmurink/handwriting/base_font.py` or its font; a test in tests/engine/
fails until then. They are gzip files named .bin, because servers treat the ending .gz in a special way.

    web/engine/data/fixes.bin     {"phrases": text of the file, "commonWords": text of the file}
    web/engine/data/letters.bin   {"letters": {"<text>|<joined right>|<joined left>": [width, height, baseline, bones]},
                                   "leftToRight": [first, last, first, last, ...], "xHeight": rows of a small x}

A letter comes as its centre line ("bones", a list of row, column, row, column ...), not as an outline: that is what the
base font is reduced to before it is drawn with the writer's pen. So the browser needs neither HarfBuzz nor the font.
"""
import gzip
import json
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402  (these need the line above)

from murmurink.fixes import phrases  # noqa: E402
from murmurink.handwriting.base_font import BaseFont, thin  # noqa: E402
from murmurink.handwriting.letters import (  # noqa: E402
    ALEFS, ARABIC_LETTERS, NON_JOINING, URDU_LETTERS, Letter, clean, runs_left_to_right)

TARGET = ROOT / "web" / "engine" / "data"
EVERY_CHARACTER = [chr(code) for code in range(sys.maxunicode + 1) if not 0xD800 <= code < 0xE000]


def letter_forms() -> list[Letter]:
    """Every Arabic and Urdu letter in every form that it can have in a word."""
    forms = [Letter("ء", False, False)]
    for text in sorted((ARABIC_LETTERS | URDU_LETTERS) - {"ء"}) + sorted("ل" + alef for alef in ALEFS):
        for joined_right in (False, True):
            forms.append(Letter(text, joined_right, False))
            if text[-1] not in NON_JOINING:
                forms.append(Letter(text, joined_right, True))
    return forms


def latin_letters() -> list[Letter]:
    """The letters of English and its loanwords, as LATIN in web/engine/ink/letters.js. The font has 300 more, which would make
    the file twice as large."""
    return [Letter(chr(code), False, False) for code in range(256) if chr(code).isalpha() and clean(chr(code)) == chr(code)]


def signs(font: BaseFont) -> list[Letter]:
    """Digits and punctuation of the base font. Other letters are left out: no handwriting is asked to draw them."""
    candidates = (Letter(c, False, False) for c in EVERY_CHARACTER
                  if unicodedata.category(c)[0] in "MNPSZ" and clean(c) == c)
    return [letter for letter in candidates if font.outline(letter)]


def describe(letter: Letter, font: BaseFont) -> list:
    """Size, baseline and centre line of one letter."""
    mask, baseline = font.mask(letter)
    return [mask.shape[1], mask.shape[0], baseline, np.argwhere(thin(mask)).ravel().tolist()]


def left_to_right() -> list[int]:
    """Ranges of the characters, other than letters, that run from left to right. JavaScript cannot tell."""
    ranges = []
    for code in map(ord, EVERY_CHARACTER):
        if not runs_left_to_right(chr(code)) or unicodedata.category(chr(code))[0] == "L":
            continue
        if ranges and ranges[-1] == code - 1:
            ranges[-1] = code
        else:
            ranges += [code, code]
    return ranges


def letters_file() -> dict:
    """What the browser knows about the base font."""
    font = BaseFont()
    return {"letters": {f"{one.text}|{one.joined_right:d}|{one.joined_left:d}": describe(one, font)
                        for one in letter_forms() + latin_letters() + signs(font)},
            "leftToRight": left_to_right(), "xHeight": font.body(Letter("x", False, False))[1]}


def fixes_file() -> dict:
    """The lists of murmurink/fixes, as they are."""
    return {"phrases": phrases.PHRASES.read_text(encoding="utf-8"),
            "commonWords": phrases.COMMON_WORDS.read_text(encoding="utf-8")}


def main() -> None:
    """Write both files."""
    TARGET.mkdir(exist_ok=True)
    for name, content in (("fixes", fixes_file()), ("letters", letters_file())):
        text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
        packed = gzip.compress(text.encode(), 9, mtime=0)
        (TARGET / f"{name}.bin").write_bytes(packed)
        print(f"{name}.bin: {len(packed) / 1000:.0f} kB, unpacked {len(text.encode()) / 1000:.0f} kB")


if __name__ == "__main__":
    main()
