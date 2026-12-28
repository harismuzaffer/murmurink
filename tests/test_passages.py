"""The suggested text must show every letter in every joined form, all digits and the usual marks."""
import re
from pathlib import Path

from khatt.server.problems import MESSAGES

WEB = Path(__file__).resolve().parents[1] / "web"
JOINS_BOTH_SIDES = "بتثجحخسشصضطظعغفقكلمنهيئ"
JOINS_ONLY_BEFORE = "اأإآدذرزوؤةى"
NEVER_JOINS = "ء"


def letter_forms(text):
    """Every (letter, joined to the one before, joined to the one after) in the text."""
    forms = set()
    for word in re.findall(r"[\u0621-\u064a]+", text):
        for i, letter in enumerate(word):
            before = i > 0 and word[i - 1] in JOINS_BOTH_SIDES and letter not in NEVER_JOINS
            after = letter in JOINS_BOTH_SIDES and i + 1 < len(word) and word[i + 1] not in NEVER_JOINS
            forms.add((letter, before, after))
    return forms


def test_every_form_is_covered():
    text = "\n".join(re.findall(r"`([^`]+)`", (WEB / "passages.js").read_text()))
    wanted = {(letter, before, after) for letter in JOINS_BOTH_SIDES for before in (0, 1) for after in (0, 1)}
    wanted |= {(letter, before, False) for letter in JOINS_ONLY_BEFORE for before in (0, 1)}
    wanted.add(("ء", False, False))
    assert wanted - letter_forms(text) == set()
    assert set("0123456789٠١٢٣٤٥٦٧٨٩.،؛:؟!()\"-") <= set(text)


def test_page_explains_every_server_problem():
    """Each problem code has an Arabic text, and both languages have the same entries."""
    english, arabic = (WEB / "strings.js").read_text().split("\n  ar: {", 1)
    keys = lambda part: set(re.findall(r"^ +(\w+): [\"{]", part, re.M))  # noqa: E731
    assert MESSAGES.keys() <= keys(arabic)
    assert keys(english) - {"en"} <= keys(arabic)
    scripts = "".join(path.read_text() for path in WEB.glob("*.js"))
    assert set(re.findall(r'Problem\("(\w+)"', scripts)) <= keys(english)
