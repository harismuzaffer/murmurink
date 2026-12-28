"""Harakat: adds the vowel marks to Arabic text, on this computer only.

    if installed():
        vowels = load()              # about 0.1 seconds
        vowels.add(["كتب", "الدرس"])  # better with a whole sentence than with a few words

The model is installed by `python -m khatt.harakat.setup`.
"""
from khatt.harakat.vowels import Vowels


def installed() -> bool:
    """Whether the model is there. Without it the option must be hidden."""
    from khatt.harakat import setup  # here, because setup also runs as a program of its own
    return setup.installed()


def load() -> Vowels:
    """Read the model. Raises FileNotFoundError when it is not installed."""
    from khatt.harakat.network import Network
    from khatt.harakat.setup import FOLDER
    return Vowels(Network(FOLDER).marks)
