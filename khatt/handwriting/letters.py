"""Facts about Arabic and Urdu writing: which letters join, which share a body, and where their dots go."""
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

# Letters that never connect to the letter after them (to their left).
NON_JOINING = set("اأإآٱدذرزوؤةىء" "ڈڑژںےۓۂۃ")
ALEFS = set("اأإآٱ")
ARABIC_LETTERS = set("ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىيٱ")
URDU_LETTERS = set("ءآأؤئابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوہۂۃھیےۓ")
LETTERS = {"ar": ARABIC_LETTERS, "ur": URDU_LETTERS}
# Text in Urdu is often typed with the Arabic characters, which look the same or almost the same.
TYPED_IN_URDU = str.maketrans("كيىهةإٱ", "کییہۃاا")

# Marks carried by each letter: (side of the body, kind).
MARKS = {
    "ب": ("below", "1"), "ت": ("above", "2"), "ث": ("above", "3"), "ن": ("above", "1"),
    "ي": ("below", "2"), "ج": ("below", "1"), "خ": ("above", "1"), "ذ": ("above", "1"),
    "ز": ("above", "1"), "ش": ("above", "3"), "ض": ("above", "1"), "ظ": ("above", "1"),
    "غ": ("above", "1"), "ف": ("above", "1"), "ق": ("above", "2"), "ة": ("above", "2"),
    "أ": ("above", "hamza"), "إ": ("below", "hamza"), "ؤ": ("above", "hamza"),
    "ئ": ("above", "hamza"), "آ": ("above", "madda"),
    "ٹ": ("above", "tah"), "ڈ": ("above", "tah"), "ڑ": ("above", "tah"),
    "پ": ("below", "3"), "چ": ("below", "3"), "ژ": ("above", "3"), "ۓ": ("above", "hamza"), "ۂ": ("above", "hamza"),
    "ۃ": ("above", "2"),
}
# Marks that a letter has only where the next one joins.
MARKS_OPEN = {"ی": ("below", "2"), "ہ": ("below", "hook")}

# Letters whose body is the same stroke once the dots are removed.
FAMILY_ANY = {"ت": "ب", "ث": "ب", "ح": "ج", "خ": "ج", "ذ": "د", "ز": "ر", "ش": "س",
              "ض": "ص", "ظ": "ط", "غ": "ع", "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و",
              "ٹ": "ب", "پ": "ب", "چ": "ج", "ڈ": "د", "ڑ": "ر", "ژ": "ر", "ۂ": "ہ", "ۃ": "ہ", "ۓ": "ے"}
FAMILY_OPEN = {"ن": "ب", "ي": "ب", "ئ": "ب", "ق": "ف", "ی": "ب"}      # at the start and in the middle only
FAMILY_CLOSED = {"ي": "ى", "ئ": "ى", "ة": "ه", "ی": "ى", "ں": "ن"}             # at the end and alone only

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
        if self.joined_left and self.text in MARKS_OPEN:
            return MARKS_OPEN[self.text]
        return MARKS.get(self.text[-1])

    @property
    def may_lack_mark(self) -> bool:
        """Many people leave out the hook of the Urdu he, and nobody misses it."""
        return self.text == "ہ"

    @property
    def turns_back(self) -> bool:
        """Whether its tail runs back to the right, under the letters before it."""
        return self.joined_right and self.text in ("ے", "ۓ")

    @property
    def is_arabic(self) -> bool:
        """False for digits, punctuation and Latin letters."""
        return self.text[0] in ARABIC_LETTERS or self.text[0] in URDU_LETTERS


def clean(text: str, language: str = "ar") -> str:
    """Drop vowel signs and tatweel, which are not drawn, and unfold ligature characters."""
    text = unicodedata.normalize("NFKC", text)
    if language == "ur":
        text = text.translate(TYPED_IN_URDU)
    else:
        # Farsi yeh and keheh look the same in the forms we draw.
        text = text.replace("ی", "ي").replace("ک", "ك")
    return "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Cf") and c != "ـ")


def split_groups(word: str, language: str = "ar") -> list[list[Letter]]:
    """Split a word into its connected groups of letters."""
    known, groups, group = LETTERS[language], [], []
    for token in split_tokens(word):
        if token[0] not in known or token == "ء":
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


# In this order they are practised.
ALPHABETS = {"ar": [*"ابتثجحخدذرزسشصضطظعغفقكلمنهويىةءأإآؤئ", "لا", "لأ", "لإ", "لآ"],
             "ur": [*"ابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوہۂۃھیےۓءأآؤئ", "لا", "لأ", "لآ"]}


@lru_cache(maxsize=2)
def every_form(language: str = "ar") -> tuple[Letter, ...]:
    """Every letter of the language in every joining form."""
    forms = {}
    for text in ALPHABETS[language]:
        for word in (text, "ب" + text, text + "ب", "ب" + text + "ب"):
            for group in split_groups(word, language):
                forms.update((letter, None) for letter in group if letter.text == text)
    return tuple(forms)
