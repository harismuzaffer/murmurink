"""Word and character error rate for Arabic text.

Normalisation (applied to both reference and hypothesis):

1. Unicode NFKC, so presentation forms and ligatures become plain letters.
2. Remove tashkeel (U+064B-U+065F, U+0670), Quranic marks, tatweel and invisible direction marks.
3. Arabic-Indic and Persian digits become 0-9.
4. Punctuation and symbols become spaces, because speech has no punctuation.
5. Lower-case any Latin letters and collapse whitespace.

"strict" stops there. "lenient" also folds spellings that Arabic writers routinely mix up:
alef forms (أ إ آ ٱ -> ا), alef maqsura (ى -> ي), and taa marbuta (ة -> ه).
Report both: a strict-only error is a spelling variant, a lenient error is a wrong word.
"""

import argparse
import json
import re
import sys
import unicodedata

DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
LENIENT_FOLDS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"})


def normalise(text, lenient=False):
    """Return text ready for comparison; see the module docstring for the rules."""
    text = unicodedata.normalize("NFKC", text)
    text = DIACRITICS.sub("", text)
    characters = []
    for character in text:
        category = unicodedata.category(character)
        if category == "Nd":
            characters.append(str(unicodedata.digit(character)))
        elif category == "Cf":
            continue  # invisible direction marks must not split a word
        elif category[0] in "LN":
            characters.append(character.lower())
        else:
            characters.append(" ")
    text = "".join(characters)
    if lenient:
        text = text.translate(LENIENT_FOLDS)
    return " ".join(text.split())


def edit_distance(reference, hypothesis):
    """Return the fewest insertions, deletions and substitutions between two sequences."""
    previous = list(range(len(hypothesis) + 1))
    for row, expected in enumerate(reference, start=1):
        current = [row]
        for column, actual in enumerate(hypothesis, start=1):
            current.append(min(
                previous[column] + 1,
                current[column - 1] + 1,
                previous[column - 1] + (expected != actual),
            ))
        previous = current
    return previous[-1]


def score(pairs, lenient=False):
    """Return corpus WER and CER for (reference, hypothesis) pairs.

    Errors are summed before dividing, so a short clip does not count as much as a long one.
    Pairs with an empty reference (silence, noise) have no error rate. Words output for them
    are reported separately as `hallucinated_words`.
    """
    word_errors = word_total = character_errors = character_total = hallucinated = 0
    for reference, hypothesis in pairs:
        reference = normalise(reference, lenient)
        hypothesis = normalise(hypothesis, lenient)
        if not reference:
            hallucinated += len(hypothesis.split())
            continue
        word_errors += edit_distance(reference.split(), hypothesis.split())
        word_total += len(reference.split())
        character_errors += edit_distance(reference, hypothesis)
        character_total += len(reference)
    return {
        "wer": word_errors / word_total if word_total else None,
        "cer": character_errors / character_total if character_total else None,
        "words": word_total,
        "characters": character_total,
        "hallucinated_words": hallucinated,
    }


def main():
    """Score a JSON-lines file whose rows have `reference` and `hypothesis`."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("results", help="JSON-lines file")
    arguments = parser.parse_args()
    with open(arguments.results, encoding="utf-8") as file:
        rows = [json.loads(line) for line in file if line.strip()]
    if not rows:
        sys.exit("The results file is empty.")
    pairs = [(row["reference"], row["hypothesis"]) for row in rows]
    print(json.dumps({"strict": score(pairs), "lenient": score(pairs, True)}, indent=2))


if __name__ == "__main__":
    main()
