"""Facts about Arabic writing: which letters join, which share a body, and where their dots go."""
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

# Letters that never connect to the letter after them (to their left).
NON_JOINING = set("اأإآٱدذرزوؤةىء")
ALEFS = set("اأإآٱ")
ARABIC_LETTERS = set("ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىيٱ")

# Marks carried by each letter: (side of the body, kind).
MARKS = {
    "ب": ("below", "1"), "ت": ("above", "2"), "ث": ("above", "3"), "ن": ("above", "1"),
    "ي": ("below", "2"), "ج": ("below", "1"), "خ": ("above", "1"), "ذ": ("above", "1"),
    "ز": ("above", "1"), "ش": ("above", "3"), "ض": ("above", "1"), "ظ": ("above", "1"),
    "غ": ("above", "1"), "ف": ("above", "1"), "ق": ("above", "2"), "ة": ("above", "2"),
    "أ": ("above", "hamza"), "إ": ("below", "hamza"), "ؤ": ("above", "hamza"),
    "ئ": ("above", "hamza"), "آ": ("above", "madda"),
}

# Letters whose body is the same stroke once the dots are removed.
FAMILY_ANY = {"ت": "ب", "ث": "ب", "ح": "ج", "خ": "ج", "ذ": "د", "ز": "ر", "ش": "س",
              "ض": "ص", "ظ": "ط", "غ": "ع", "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و"}
FAMILY_OPEN = {"ن": "ب", "ي": "ب", "ئ": "ب", "ق": "ف"}      # at the start and in the middle only
FAMILY_CLOSED = {"ي": "ى", "ئ": "ى", "ة": "ه"}             # at the end and alone only

# An opening bracket is the right-hand one in Arabic, so its shape is mirrored.
MIRRORED = str.maketrans("()[]{}«»<>", ")(][}{»«><")


@dataclass(frozen=True)
class Letter:
    """One drawn letter. Lam-alef is one letter, because its strokes cannot be cut apart."""

    text: str
    joined_right: bool  # connected to the letter before it
    joined_left: bool  # connected to the letter after it

    @property
    def family(self) -> str:
        """Name shared by the letters that have the same body in this form."""
        if len(self.text) == 2:
            return "لا"
        special = FAMILY_OPEN if self.joined_left else FAMILY_CLOSED
        return special.get(self.text, FAMILY_ANY.get(self.text, self.text))

    @property
    def mark(self) -> tuple[str, str] | None:
        """Side and kind of the dots or hamza, if the letter has any."""
        return MARKS.get(self.text[-1])

    @property
    def is_arabic(self) -> bool:
        """False for digits, punctuation and Latin letters."""
        return self.text[0] in ARABIC_LETTERS


def clean(text: str) -> str:
    """Drop vowel signs and tatweel, which are not drawn, and unfold ligature characters."""
    # Farsi yeh and keheh look the same in the forms we draw.
    text = unicodedata.normalize("NFKC", text).replace("ی", "ي").replace("ک", "ك")
    return "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Cf") and c != "ـ")


def split_groups(word: str) -> list[list[Letter]]:
    """Split a word into its connected groups of letters."""
    groups, group = [], []
    for token in split_tokens(word):
        if token[0] not in ARABIC_LETTERS or token == "ء":
            if group:
                groups.append(group)
            groups.append([token])
            group = []
            continue
        group.append(token)
        if token[-1] in NON_JOINING:
            groups.append(group)
            group = []
    if group:
        groups.append(group)
    return [[Letter(t, k > 0, k < len(g) - 1) for k, t in enumerate(g)] for g in groups]


def split_tokens(word: str) -> list[str]:
    """Characters of a word, with lam-alef kept together."""
    tokens = []
    for c in word:
        if tokens and tokens[-1] == "ل" and c in ALEFS:
            tokens[-1] += c
        else:
            tokens.append(c)
    return tokens


def order_on_paper(word: str) -> list[int]:
    """Position in the text of each character, from the right edge of the word to the left.

    Numbers and Latin words run left to right inside Arabic text, so their order is reversed.
    """
    order, i = [], 0
    while i < len(word):
        j = i + 1
        if runs_left_to_right(word[i]):
            while j < len(word) and (runs_left_to_right(word[j]) or inside_number(word, j)):
                j += 1
        order += range(j - 1, i - 1, -1)
        i = j
    return order


def runs_left_to_right(c: str) -> bool:
    return c.isdigit() or unicodedata.bidirectional(c) == "L"


def inside_number(word: str, i: int) -> bool:
    """A decimal point or a colon between two digits belongs to the number."""
    return word[i] in ".,:/٫٬" and word[i - 1].isdigit() and word[i + 1:i + 2].isdigit()


def as_drawn(word: str) -> str:
    """Characters of a word in the order they are placed, right to left."""
    return "".join(word[i] for i in order_on_paper(word)).translate(MIRRORED)


@lru_cache(maxsize=1)
def every_form() -> tuple[Letter, ...]:
    """Every Arabic letter in every joining form."""
    forms = {}
    for text in [*"ابتثجحخدذرزسشصضطظعغفقكلمنهويىةءأإآؤئ", "لا", "لأ", "لإ", "لآ"]:
        for word in (text, "ب" + text, text + "ب", "ب" + text + "ب"):
            for group in split_groups(word):
                forms.update((letter, None) for letter in group if letter.text == text)
    return tuple(forms)
