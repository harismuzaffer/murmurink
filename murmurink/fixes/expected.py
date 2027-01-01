"""What the recogniser is told to expect: the phrases of the list, and the user's own words."""
from murmurink.fixes.phrases import read_common_words, read_phrases, simple

SHORTEST = 4  # letters of a single word; shorter ones are part of too many others
ENGLISH_PARTS = {"peace", "upon", "prophet"}  # of listed phrases; the list of ordinary words leaves them out


def expected(language: str, own_words: list[str]) -> list[str]:
    """Phrases for one language, and their unusual words, because people also say those alone.

    Own words in the letters of another language are left out: the recogniser could not write them well.
    """
    phrases = [phrase.text for phrase in read_phrases().get(language, [])]
    phrases += [text for text in own_words if text.isascii() == (language == "en")]
    ordinary = read_common_words().get(language, frozenset()) | ENGLISH_PARTS
    parts = [word for phrase in phrases for word in phrase.split()
             if len(word) >= SHORTEST and simple(word) not in ordinary]
    return list(dict.fromkeys(phrases + parts))
