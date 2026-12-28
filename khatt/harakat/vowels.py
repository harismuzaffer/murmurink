"""Puts the marks that the model chooses into words, without ever changing anything else in them."""
from collections.abc import Callable

FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652"
HARAKAT = frozenset((FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN))
TATWEEL = "ـ"
# Letters that can carry a mark, the Farsi ya and kaf and the alef of connection included.
LETTERS = frozenset("ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىيٱیک")
SENTENCE_END = (".", "!", "?", "؟", "…")
LONGEST = 600  # characters read at once; the model was tested by its author up to 1024


def without_harakat(text: str) -> str:
    """The text as it is usually written."""
    return "".join(c for c in text if c not in HARAKAT)


class Vowels:
    """Adds harakat to words. `choose` gives the marks for each character of a text without any."""

    def __init__(self, choose: Callable[[str], list[str]]):
        self.choose = choose

    def add(self, words: list[str]) -> list[str]:
        """The same words with harakat. Marks that are already there stay as they are."""
        done = []
        for sentence in split_sentences(words):
            bare = [without_harakat(word).replace(TATWEEL, "") for word in sentence]
            marks = self.choose(" ".join(bare))
            start = 0
            for word, letters in zip(sentence, bare):
                done.append(add_marks(word, marks[start:start + len(letters)]))
                start += len(letters) + 1
        return done


def split_sentences(words: list[str]) -> list[list[str]]:
    """Sentences, because word endings depend on the whole sentence and on nothing outside it."""
    sentences, sentence, length = [], [], 0
    for word in words:
        if sentence and length + len(word) > LONGEST:
            sentences.append(sentence)
            sentence, length = [], 0
        sentence.append(word)
        length += len(word) + 1
        if word.endswith(SENTENCE_END):
            sentences.append(sentence)
            sentence, length = [], 0
    return sentences + [sentence] if sentence else sentences


def add_marks(word: str, marks: list[str]) -> str:
    """Insert marks behind the letters of a word. Only inserting, so no letter can change."""
    result, i, choices = [], 0, iter(marks)
    while i < len(word):
        end = i + 1
        while end < len(word) and word[end] in HARAKAT:
            end += 1
        written = word[i + 1:end]
        choice = "" if word[i] in HARAKAT or word[i] == TATWEEL else next(choices, "")
        if word[i] in LETTERS:
            if FATHATAN in choice and word[end:end + 2] in ("ا" + FATHATAN, "ى" + FATHATAN):
                choice = choice.replace(FATHATAN, FATHA)  # the writer puts this tanwin on the alef: one is enough
            written = combine(written, choice)
        result += word[i], written
        i = end
    return "".join(result)


def combine(written: str, choice: str) -> str:
    """The marks of one letter. Marks that are already there always stay; a shadda or its vowel may be added."""
    marks = set(choice) & HARAKAT
    if written == SHADDA:
        marks = marks - {SUKUN} | {SHADDA}
    elif written and not set(written) <= marks:
        return written
    # Vowel before shadda is the order of Unicode's normal form, so normalising never changes the text.
    return written if set(written) == marks else "".join(sorted(marks))
