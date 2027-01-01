"""Decide which recognised words to show, and which will never change again.

The recogniser rewrites its last word several times a second, often while it is still being spoken.
Showing every guess makes the page flicker; waiting for certainty makes it slow. So only the last
word waits, for SHOW_AFTER seconds of audio, and it stops waiting as soon as another word follows.
A word settles once it has stayed the same for SETTLE_AFTER seconds and another word follows it.
When the speaker makes a pause no word follows, so then PAUSE_AFTER seconds without a change are enough.
TinyASR ends a sentence only after 1.6 seconds of silence, and every small noise starts that time again.
The measurements behind these values are in docs/tickets/B1.md and S2.md.
"""
from dataclasses import dataclass

from murmurink.speech import Transcript

SHOW_AFTER = 0.14
SETTLE_AFTER = 1.0
PAUSE_AFTER = 1.2
PAUSE_OVERLAP = 0.5  # a word that starts so soon before a pause is noticed may already be a new one
SAME_WORD_WITHIN = 0.6  # seconds a word's time may move between two passes
MARKS = ".،؟!؛:…\"'«»,?;"


@dataclass(frozen=True)
class Word:
    """One recognised word and when it was spoken, in seconds."""

    text: str
    start: float
    end: float
    language: str = ""  # the one it was read in


class Settler:
    """Follows one recording."""

    def __init__(self, show_after=SHOW_AFTER, settle_after=SETTLE_AFTER, pause_after=PAUSE_AFTER):
        self.show_after, self.settle_after, self.pause_after = show_after, settle_after, pause_after
        self.settled: list[str] = []
        self.times: list[tuple[float, float]] = []  # when the settled words were spoken
        self.settled_until = 0.0  # when the last settled word was spoken
        self.silent_until = 0.0  # up to here a pause has settled everything
        self.keys: list[str] = []
        self.since: list[float] = []  # when each open word took its present form
        self.shown: list[str] = []  # open words on screen

    def update(self, now: float, words: list[Word], committed: int = 0) -> Transcript:
        """Take all of the recogniser's words so far; the first `committed` are final."""
        fresh = self._open_words(words)
        self._note_changes(now, fresh)
        final = committed - (len(words) - len(fresh))
        count = 0
        while count < len(fresh) and (count < final or self._is_steady(now, count, len(fresh))):
            count += 1
        if final < count == len(fresh):
            self.silent_until = now - PAUSE_OVERLAP
        self._settle(fresh[:count])
        return Transcript(list(self.settled), self._visible(now, fresh[count:]), list(self.times))

    def finish(self, words: list[Word]) -> Transcript:
        """The recording is over: settle whatever is left."""
        self._settle(self._open_words(words))
        self.shown = []
        return Transcript(list(self.settled), [], list(self.times))

    def _open_words(self, words: list[Word]) -> list[Word]:
        """The words after the settled ones.

        Neither counting nor timing alone finds them: words merge and split, and times move by a few
        frames between passes. So look for the last settled word near the time it was spoken. After a pause
        TinyASR may still correct the words before it, or move them further; those must not come again.
        """
        return [word for word in self._after_settled(words) if word.end >= self.silent_until]

    def _after_settled(self, words: list[Word]) -> list[Word]:
        if not self.settled:
            return words
        last = self.settled[-1].strip(MARKS)
        same = [i for i, word in enumerate(words)
                if abs(word.end - self.settled_until) < SAME_WORD_WITHIN and word.text.strip(MARKS) == last]
        if same:
            return words[min(same, key=lambda i: abs(words[i].end - self.settled_until)) + 1:]
        first = len(words)
        while first and (words[first - 1].start + words[first - 1].end) / 2 > self.settled_until:
            first -= 1
        return words[first:]

    def _note_changes(self, now: float, fresh: list[Word]) -> None:
        # The recogniser moves its full stop to the newest word each time, so marks do not count as changes.
        keys = [word.text.strip(MARKS) for word in fresh]
        since = []
        for index, key in enumerate(keys):
            # A word may move by one place when a correction adds or removes another.
            places = [i for i in (index, index - 1, index + 1) if 0 <= i < len(self.keys) and self.keys[i] == key]
            since.append(self.since[places[0]] if places else now)
        self.keys, self.since = keys, since

    def _is_steady(self, now: float, index: int, total: int) -> bool:
        is_last = index == total - 1
        return now - self.since[index] >= (self.pause_after if is_last else self.settle_after)

    def _settle(self, words: list[Word]) -> None:
        if not words:
            return
        self.settled += [word.text for word in words]
        self.times += [(word.start, word.end) for word in words]
        self.settled_until = words[-1].end
        self.keys, self.since = self.keys[len(words):], self.since[len(words):]
        self.shown = self.shown[len(words):]

    def _visible(self, now: float, words: list[Word]) -> list[str]:
        steady = len(words)
        while steady and now - self.since[steady - 1] < self.show_after:
            is_new, is_followed = steady > len(self.shown), steady < len(words)
            if is_new and is_followed:
                break
            steady -= 1
        # Where an older guess is already on screen, it stays until its replacement is steady.
        visible = [word.text for word in words[:steady]] + self.shown[steady:len(words)]
        if visible:
            # A full stop on the newest word is nearly always a guess.
            visible[-1] = visible[-1].rstrip(".،…") or visible[-1]
        self.shown = visible
        return list(visible)
