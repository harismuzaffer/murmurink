"""Notice that the speaker has gone over to another language, and follow.

The language of the recording is the starting guess, and its words are shown at once, as in any recording. At the start
of each phrase, after a pause, a small model also says which language it hears. Only if it doubts the present one, the
recognisers of the others try the same sound. If another language is clearly better, the phrase is read again in it from
its start, and those words take the place of the wrong ones. The next phrase then starts in that language.

Until that is decided, no word of the phrase settles, because settled words never change. A few words of another language
inside a phrase are not noticed: that would take longer than they last.
The rules and limits below were measured on recorded speech: docs/research/mixed-languages.md and docs/tickets/M3.md.
"""
import math
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

import numpy as np

from murmurink.speech import SAMPLE_RATE, Transcript
from murmurink.speech.settling import PAUSE_AFTER, PAUSE_OVERLAP, Settler, Word

LOOK_EVERY = 0.1  # seconds between two looks for the start or end of a phrase
PAUSE = 0.5  # seconds of silence that end a phrase
ONSET = 0.4  # seconds in which speech must have begun
LEAD = 0.1  # and this much before them belongs to the phrase too
CHECKS = (1.0, 1.4, 2.2, 3.2)  # seconds of speech after which the language is checked
SHORTEST = 0.7  # seconds of speech that are enough for a check when the phrase is over
LEAVE_AFTER = 1.4  # and to go anywhere but back to the chosen language: a few quoted words are shorter

SURE = 0.9  # the present language is this likely: no more checks in this phrase
DOUBT = 0.5  # it is less likely than this: the recognisers are asked too
POSSIBLE = 0.01  # languages less likely than this are not tried
LEAVE = 3.0  # by how much another language must be better,
COME_BACK = 2.0  # and by how much if it is the one that the user has chosen
READS_WELL = 1.0  # what it must reach in any case: if no recogniser can read the sound, nothing is certain
# A name between two short pauses is a phrase of its own, and easily sounds like another language. So its recogniser must
EACH_WELL = 0.6  # be this sure of the average piece of a word (1 is certain),
SHORT = 2.2  # and in less speech than this many seconds
AHEAD = 1.0  # it must also read this much better than the recogniser of the present language.
READING_WEIGHT = 0.3  # of what the recognisers say, against the small model
ALMOST_NONE = 0.001  # keeps the logarithm finite

LATIN, ARABIC_LETTERS = re.compile("[A-Za-z]"), re.compile("[\u0600-\u06ff]")


class Hearing(Protocol):
    """Finds speech, and names its language."""

    def speech(self, sound: np.ndarray) -> np.ndarray: ...

    def chances(self, sound: np.ndarray, languages: Sequence[str]) -> dict[str, float]: ...


class Reading(Protocol):
    """Reads a recording in one language."""

    committed: list[Word]
    words: list[Word]

    def push(self, pcm: np.ndarray) -> None: ...

    def finish(self) -> None: ...


class Judge:
    """Says which language a sound is in. `readers` has a function for each language, which tries to read a sound."""

    def __init__(self, hearing: Hearing, readers: Mapping[str, Callable[[np.ndarray], list[tuple[str, float]]]]):
        self.hearing, self.readers = hearing, readers

    def speech(self, sound: np.ndarray) -> np.ndarray:
        """Only the parts in which somebody speaks."""
        return self.hearing.speech(sound)

    def language(self, speech: np.ndarray, present: str, chosen: str) -> tuple[str, bool]:
        """The language to go on in, and whether that is so clear that no further check is needed."""
        chances = self.hearing.chances(speech, list(self.readers))
        if chances[present] > DOUBT:
            return present, chances[present] > SURE
        allowed = self.readers if len(speech) >= samples(LEAVE_AFTER) else {present, chosen}
        if len(allowed) == 1:
            return present, False
        tried = [one for one in self.readers if one == present or one in allowed and chances[one] > POSSIBLE]
        fits = self.fits(speech, tried)
        scores = {one: math.log(chances[one] + ALMOST_NONE) + READING_WEIGHT * fits[one][0] for one in tried}
        best = max(scores, key=scores.get)
        needed = scores[present] + (COME_BACK if best == chosen else LEAVE)
        if scores[best] <= max(needed, READS_WELL):
            return present, False
        (fit, each), (present_fit, _) = fits[best], fits[present]
        is_clear = each > EACH_WELL and (len(speech) >= samples(SHORT) or fit > present_fit + AHEAD)
        return (best if best == chosen or is_clear else present), False

    def fits(self, speech: np.ndarray, tried: list[str]) -> dict[str, tuple[float, float]]:
        """How well the recogniser of each language reads the speech: in all, and per piece."""
        fits = dict.fromkeys(tried, (0.0, 0.0))
        for one in tried:
            pieces = self.readers[one](speech)
            fit = sum(likely + 1 for _, likely in pieces)  # many pieces that are likely
            each = fit / max(len(pieces), 1)
            # The Urdu recogniser can write English too. Then it speaks for English, a little less than that one itself.
            if one == "ur" and "en" in fits and is_mostly_latin(pieces):
                fits["en"] = max(fits["en"], (0.9 * fit, each))
            else:
                fits[one] = max(fits[one], (fit, each))
        return fits


def is_mostly_latin(pieces: list[tuple[str, float]]) -> bool:
    """Whether more pieces have Latin letters than Arabic ones."""
    return sum(bool(LATIN.search(piece)) - bool(ARABIC_LETTERS.search(piece)) for piece, _ in pieces) > 0


class HoldingSettler(Settler):
    """A Settler that also keeps the language of each word, and lets no word settle that ends after `hold`."""

    def __init__(self):
        super().__init__()
        self.hold = math.inf
        self.open: list[Word] = []  # the words after the settled ones
        self.languages: list[str] = []  # of the settled words

    def update(self, now: float, words: list[Word], committed: int = 0) -> Transcript:
        """As in any Settler. `committed` words are final for the recogniser, but not if their language may be wrong."""
        before = self.silent_until
        transcript = super().update(now, words, sum(word.end < self.hold for word in words[:committed]))
        if self.silent_until > before:
            # These words may have waited for the hold, not for the pause rule, and new ones may be on their way already.
            last = self.settled_until + PAUSE_AFTER - PAUSE_OVERLAP
            self.silent_until = max(before, min(self.silent_until, last))
        return transcript

    def read_again(self, start: float) -> None:
        """What was shown of the words after `start` was in the wrong language: its replacement need not wait."""
        del self.shown[sum(middle(word) < start for word in self.open):]

    def languages_with(self, newest: list[str]) -> list[str]:
        """The languages of the settled words and of the newest, which are the first open ones."""
        return self.languages + [word.language for word in self.open[:len(newest)]]

    def _open_words(self, words: list[Word]) -> list[Word]:
        self.open = super()._open_words(words)
        return self.open

    def _is_steady(self, now: float, index: int, total: int) -> bool:
        return self.open[index].end < self.hold and super()._is_steady(now, index, total)

    def _settle(self, words: list[Word]) -> None:
        super()._settle(words)
        self.languages += [word.language for word in words]
        self.open = self.open[len(words):]


class NoticingSession:
    """One recording that follows the speaker into another language.

    `read(language, start)` begins to read in a language from a second of the recording on.
    """

    def __init__(self, language: str, read: Callable[..., Reading], judge: Judge):
        self.chosen = self.language = language
        self.read, self.judge = read, judge
        self.reader = read(language)
        self.earlier: list[Word] = []  # words of the readers before this one
        self.settler = HoldingSettler()
        self.last = Transcript(language=language)
        self.finished = False
        # All places in the recording are counted in samples.
        self.sound = np.zeros(0, np.float32)  # the end of the recording, as far as it may be needed again
        self.heard = 0  # the length of the recording
        self.looked = 0  # up to where phrases have been looked for
        self.phrase: int | None = None  # where the present phrase starts; None in a pause
        self.checks: list[float] = []  # still to be made in this phrase

    def feed(self, pcm: np.ndarray) -> Transcript | None:
        """Take float32 samples; return the new transcript, or None if nothing changed."""
        if self.finished:
            raise RuntimeError("This recording is already finished")
        pcm = np.ascontiguousarray(pcm, dtype=np.float32)
        self.sound = np.concatenate([self.sound, pcm])
        self.heard += len(pcm)
        self.reader.push(pcm)
        # Step by step, also when much sound comes at once, so that no pause in it is missed.
        while self.looked + samples(LOOK_EVERY) <= self.heard:
            self.looked += samples(LOOK_EVERY)
            self._look()
        self._forget_sound()
        words = self.earlier + self.reader.words
        committed = len(self.earlier) + len(self.reader.committed)
        transcript = self._with_languages(self.settler.update(self.heard / SAMPLE_RATE, words, committed))
        if transcript == self.last:
            return None
        self.last = transcript
        return transcript

    def finish(self) -> Transcript:
        """End the recording and settle every word."""
        if not self.finished:
            self.finished = True
            self._end_phrase(self.heard)
            self.reader.finish()
            self.last = self._with_languages(self.settler.finish(self.earlier + self.reader.words))
        return self.last

    def _with_languages(self, transcript: Transcript) -> Transcript:
        return Transcript(transcript.settled, transcript.newest, transcript.times,
                          self.settler.languages_with(transcript.newest), self.language)

    # Phrases

    def _look(self) -> None:
        """Look at the sound up to `looked`: has a phrase begun or ended, and is a check due?"""
        if self.phrase is None:
            if self._has_speech(ONSET):
                self.phrase = max(0, self.looked - samples(ONSET + LEAD))
                self.checks = list(CHECKS)
                self.settler.hold = self.phrase / SAMPLE_RATE
        elif not self._has_speech(PAUSE):
            self._end_phrase(self.looked)
        elif self.checks and self.looked - self.phrase >= samples(self.checks[0]):
            speech = self.judge.speech(self._cut(self.phrase, self.looked))
            if len(speech) >= samples(self.checks[0]):
                self.checks = [check for check in self.checks if len(speech) < samples(check)]
                self._check(speech)

    def _end_phrase(self, end: int) -> None:
        """A last check with all of the phrase, unless its language is clear."""
        if self.phrase is not None and self.checks:
            speech = self.judge.speech(self._cut(self.phrase, end))
            if len(speech) >= samples(SHORTEST):
                self._check(speech)
        self.phrase, self.checks = None, []
        self.settler.hold = math.inf

    def _check(self, speech: np.ndarray) -> None:
        language, is_clear = self.judge.language(speech, self.language, self.chosen)
        if language != self.language:
            self._go_over(language)
        if is_clear:
            self.checks = []
        if not self.checks:
            self.settler.hold = math.inf

    def _go_over(self, language: str) -> None:
        """Read the present phrase again, in this language."""
        start = self.phrase / SAMPLE_RATE
        self.earlier += [word for word in self.reader.words if middle(word) < start]
        self.language = language
        self.reader = self.read(language, start)
        self.reader.push(self._cut(self.phrase, self.heard))
        self.settler.read_again(start)

    # Sound

    def _has_speech(self, seconds: float) -> bool:
        return len(self.judge.speech(self._cut(self.looked - samples(seconds), self.looked))) > 0

    def _cut(self, start: int, end: int) -> np.ndarray:
        """The sound between two places of the recording."""
        first = self.heard - len(self.sound)
        return self.sound[max(0, start - first):max(0, end - first)]

    def _forget_sound(self) -> None:
        """Keep the phrase while its language is not clear, and always enough for the next look."""
        needed = self.looked - samples(PAUSE + ONSET)
        if self.checks:
            needed = min(needed, self.phrase)
        self.sound = self._cut(needed, self.heard)


def samples(seconds: float) -> int:
    """How many samples these are."""
    return round(seconds * SAMPLE_RATE)


def middle(word: Word) -> float:
    """The second in the middle of a word."""
    return (word.start + word.end) / 2
