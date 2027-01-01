"""Which handwriting readers are installed. It imports none of them, because they bring a large library along that only
learning needs."""
from pathlib import Path

READERS = Path(__file__).resolve().parents[2] / "models" / "handwriting"
FOLDERS = {"ar": READERS / "htr-small", "en": READERS / "english-reader", "ur": READERS / "urdu-reader"}
FILES = {"en": ("reader.onnx", "letters.json"), "ur": ("reader.onnx", "vocab.json")}


def is_installed(language: str) -> bool:
    """Whether pages in English or Urdu can be read here."""
    return all((FOLDERS[language] / name).is_file() for name in FILES[language])


def languages() -> list[str]:
    """The languages whose handwriting can be learned here. Arabic is always offered, also without its reader:
    whoever tries it is told what to install."""
    return ["ar", *(language for language in FILES if is_installed(language))]
