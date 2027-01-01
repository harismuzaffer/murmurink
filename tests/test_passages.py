"""The suggested text must show every letter in every joined form, all digits and the usual marks."""
import re
import string
from pathlib import Path

from murmurink.handwriting.letters import clean, every_form, split_groups
from murmurink.server.problems import MESSAGES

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


def passages():
    """The texts in Arabic, English and Urdu."""
    return re.findall(r"`([^`]+)`", (WEB / "passages.js").read_text())


def test_every_form_is_covered():
    text = passages()[0]
    wanted = {(letter, before, after) for letter in JOINS_BOTH_SIDES for before in (0, 1) for after in (0, 1)}
    wanted |= {(letter, before, False) for letter in JOINS_ONLY_BEFORE for before in (0, 1)}
    wanted.add(("ء", False, False))
    assert wanted - letter_forms(text) == set()
    assert set("0123456789٠١٢٣٤٥٦٧٨٩.،؛:؟!()\"-") <= set(text)


def test_every_english_letter_is_covered():
    text = passages()[1]
    assert set(string.ascii_letters + string.digits + ".,;:?!()\"-'&") <= set(text)
    assert all(text.count(letter) > 1 for letter in string.ascii_lowercase)
    assert len(text.splitlines()) == 8


def test_every_urdu_form_is_covered():
    text = passages()[2]
    shown = {letter for word in text.split() for group in split_groups(clean(word, "ur"), "ur") for letter in group}
    missing = {form.text for form in every_form("ur") if form not in shown}
    assert missing == {"ۓ", "ئ", "لأ", "لآ"}  # Urdu words have these only inside, or write them in another way
    assert set("0123456789۰۱۲۳۴۵۶۷۸۹۔،؛:؟!()\"-") <= set(text)


def test_page_explains_every_server_problem():
    """Each problem code has an Arabic text, and both languages have the same entries."""
    english, arabic = (WEB / "strings.js").read_text().split("\n  ar: {", 1)
    keys = lambda part: set(re.findall(r"^ +(\w+): [\"{]", part, re.M))  # noqa: E731
    assert MESSAGES.keys() <= keys(arabic)
    assert keys(english) - {"en"} <= keys(arabic)
    scripts = "".join(path.read_text() for path in WEB.glob("*.js"))
    assert set(re.findall(r'Problem\("(\w+)"', scripts)) <= keys(english)
