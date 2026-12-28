"""Arabic text normalisation used for every error rate in docs/research/speech.md."""
import re
import unicodedata

# Harakat, superscript alef, Quranic marks and tatweel: spelling-neutral marks.
_MARKS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LETTERS = str.maketrans("أإآٱىة", "اااايه")


def normalise(text: str, fold_letters: bool = False) -> str:
    """Strip diacritics and punctuation; optionally fold alef/ya/ta-marbuta forms.

    fold_letters=False is "strict": a missing hamza counts as an error.
    fold_letters=True is "folded": the usual Arabic ASR leaderboard convention.
    """
    text = unicodedata.normalize("NFKC", text)
    text = _MARKS.sub("", text).translate(_DIGITS).lower()
    text = "".join(c if c.isalnum() else " " for c in text)
    if fold_letters:
        text = text.translate(_LETTERS)
    return " ".join(text.split())
