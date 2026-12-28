"""Arabic text facts the prototype needs: joining, letter families and marks."""
from dataclasses import dataclass

# Letters that never connect to the letter after them (to their left).
NON_JOINING = set("اأإآٱدذرزوؤةىء")
ALEFS = set("اأإآ")
ARABIC_LETTERS = set("ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي")
DIACRITICS = set("ًٌٍَُِّْـٰ")

# Marks carried by each letter: (side, kind). Side is relative to the body.
MARKS = {
    "ب": ("below", "1"), "ت": ("above", "2"), "ث": ("above", "3"), "ن": ("above", "1"),
    "ي": ("below", "2"), "ج": ("below", "1"), "خ": ("above", "1"), "ذ": ("above", "1"),
    "ز": ("above", "1"), "ش": ("above", "3"), "ض": ("above", "1"), "ظ": ("above", "1"),
    "غ": ("above", "1"), "ف": ("above", "1"), "ق": ("above", "2"), "ة": ("above", "2"),
    "أ": ("above", "hamza"), "إ": ("below", "hamza"), "ؤ": ("above", "hamza"),
    "ئ": ("above", "hamza"), "آ": ("above", "madda"),
}

# Letters whose body is the same stroke once dots are removed.
FAMILY_ANY = {"ت": "ب", "ث": "ب", "ح": "ج", "خ": "ج", "ذ": "د", "ز": "ر", "ش": "س",
              "ض": "ص", "ظ": "ط", "غ": "ع", "أ": "ا", "إ": "ا", "آ": "ا", "ؤ": "و"}
FAMILY_OPEN = {"ن": "ب", "ي": "ب", "ئ": "ب", "ق": "ف"}       # initial and medial forms only
FAMILY_CLOSED = {"ي": "ى", "ئ": "ى", "ة": "ه"}              # final and isolated forms only


@dataclass(frozen=True)
class Letter:
    """One drawn letter. Lam-alef is one letter because its strokes cannot be cut apart."""
    text: str
    joined_right: bool   # connected to the previous letter
    joined_left: bool    # connected to the next letter

    @property
    def family(self):
        """Key shared by letters with the same body stroke in this form."""
        if len(self.text) == 2:
            return "لا"
        special = FAMILY_OPEN if self.joined_left else FAMILY_CLOSED
        return special.get(self.text, FAMILY_ANY.get(self.text, self.text))

    @property
    def mark(self):
        return MARKS.get(self.text[-1])


def clean(text):
    """Drop vowel signs and tatweel, which the glyph store does not model."""
    return "".join(c for c in text if c not in DIACRITICS)


def split_paws(word):
    """Split a word into connected groups; each group is a list of Letter."""
    tokens, i = [], 0
    while i < len(word):
        if word[i] == "ل" and word[i + 1:i + 2] and word[i + 1] in ALEFS:
            tokens.append(word[i:i + 2])
            i += 2
        else:
            tokens.append(word[i])
            i += 1
    paws, group = [], []
    for token in tokens:
        if token[0] not in ARABIC_LETTERS or token == "ء":
            if group:
                paws.append(group)
            paws.append([token])
            group = []
            continue
        group.append(token)
        if token[-1] in NON_JOINING:
            paws.append(group)
            group = []
    if group:
        paws.append(group)
    return [[Letter(t, k > 0, k < len(g) - 1) for k, t in enumerate(g)] for g in paws]


def to_visual(text):
    """Left-to-right order as seen on paper: reverse everything except digit runs."""
    out, i = [], 0
    while i < len(text):
        j = i
        while j < len(text) and text[j].isdigit():
            j += 1
        if j > i:
            out.append(text[i:j])
        else:
            out.append(text[i])
            j = i + 1
        i = j
    return "".join(reversed(out))
