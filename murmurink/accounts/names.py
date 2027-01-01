"""Names of accounts: which are allowed, and which count as the same."""
import re
import unicodedata

from murmurink.accounts.problems import AccountProblem

MIN_NAME, MAX_NAME = 2, 40
LONGEST = 10 * MAX_NAME  # nothing longer is looked at
BETWEEN = " .-_'"
HARAKAT = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670"
DIGITS = "0123456789٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹"
# Letters that look alike in most fonts. Accents and hamzas on letters are left out before this.
LOOK_ALIKES = str.maketrans({
    "0": "o", "ø": "o", "1": "l", "i": "l", "ı": "l", "ł": "l", "đ": "d", "ħ": "h", "ŧ": "t",
    "ٱ": "ا", "ى": "ي", "ی": "ي", "ې": "ي", "ے": "ي", "ک": "ك", "ڪ": "ك", "ں": "ن",
    "ة": "ه", "ہ": "ه", "ھ": "ه", "ە": "ه", "ۃ": "ه",
})


def clean_name(name) -> str:
    """The name as it will be shown, or a problem if it cannot be used.

    Only letters of one alphabet, so that no name can pass for another one with foreign letters, and no
    invisible or direction characters, which could make a list show something else than it says.
    """
    if not isinstance(name, str) or len(name) > LONGEST:
        raise AccountProblem("bad_name")
    name = re.sub(" +", " ", unicodedata.normalize("NFKC", name)).strip(" ")
    alphabets = {alphabet(c) for c in name if c not in BETWEEN + HARAKAT + DIGITS}
    is_good = (len(alphabets) == 1 and None not in alphabets
               and MIN_NAME <= len(name) <= MAX_NAME and len(name_key(name)) >= MIN_NAME
               and name[0] not in BETWEEN + HARAKAT and name[-1] not in BETWEEN
               and not re.search(rf"[{HARAKAT}]{{3}}", name))  # more marks on one letter grow out of the line
    if not is_good:
        raise AccountProblem("bad_name")
    return name


def alphabet(letter: str) -> str | None:
    """Which of the two alphabets a letter belongs to, if any."""
    if "A" <= letter <= "\u024f" and unicodedata.category(letter) in ("Lu", "Ll"):
        return "latin"
    if "\u0621" <= letter <= "\u06d3" and unicodedata.category(letter) == "Lo":
        return "arabic"
    return None


def name_key(name: str) -> str:
    """What two names have in common that count as the same: case, marks, spaces and look-alikes are left out.

    Works for any text, also one that is not allowed as a name, because people log in with it.
    """
    if len(name) > LONGEST:
        return ""
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", name).casefold())
    text = "".join(c for c in text if unicodedata.category(c) not in ("Mn", "Cs") and c not in BETWEEN)
    text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    return text.translate(LOOK_ALIKES)
