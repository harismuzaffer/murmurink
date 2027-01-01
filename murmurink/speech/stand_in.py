"""Stand-in speech engine: scripted Arabic words in time with the voice it hears.

It does not recognise anything. It counts samples loud enough to be a voice, so silence gives no
words, and it first gets some words wrong and then corrects them, as a live engine does.
"""
import numpy as np

from murmurink.speech import SAMPLE_RATE, Transcript

# (what is shown first, what it becomes). Most words are right at once.
SCRIPT = [
    ("السلام", "السلام"), ("عليك", "عليكم"), ("هذا", "هذا"), ("نص", "نصّ"), ("تجري", "تجريبي"),
    ("يظهر", "يظهر"), ("أثنا", "أثناء"), ("الكلام،", "الكلام،"), ("كلم", "كلمة"), ("بعد", "بعد"),
    ("كلمة", "كلمة"), ("وتبقى", "وتبقى"), ("الكلمات", "الكلمات"), ("القديم", "القديمة"),
    ("في", "في"), ("مكان", "مكانها"), ("لا", "لا"), ("تتحرك", "تتحرك."),
]
SECONDS_PER_WORD = 0.35
SECONDS_TO_CORRECT = 0.25
WORDS_UNTIL_SETTLED = 3
VOICE_LEVEL = 0.01  # root mean square; quieter chunks count as silence


class ScriptedSession:
    """One recording of the stand-in engine."""

    def __init__(self):
        self.voiced_samples = 0
        self.last = Transcript()

    def feed(self, pcm):
        """Count voiced samples and return the script so far, or None if nothing changed."""
        if len(pcm) and np.sqrt(np.mean(np.square(pcm))) >= VOICE_LEVEL:
            self.voiced_samples += len(pcm)
        transcript = self.transcript()
        if transcript == self.last:
            return None
        self.last = transcript
        return transcript

    def finish(self):
        """Settle every word that has appeared, in its corrected form."""
        count = self.words_heard()
        return Transcript([self.word(i, corrected=True) for i in range(count)], [], self.times(count))

    def words_heard(self):
        return int(self.voiced_samples / SAMPLE_RATE / SECONDS_PER_WORD)

    def transcript(self):
        count = self.words_heard()
        seconds = self.voiced_samples / SAMPLE_RATE
        words = [self.word(i, corrected=seconds >= (i + 1) * SECONDS_PER_WORD + SECONDS_TO_CORRECT)
                 for i in range(count)]
        settled = max(0, count - WORDS_UNTIL_SETTLED)
        return Transcript(words[:settled], words[settled:], self.times(settled))

    @staticmethod
    def times(count):
        return [(i * SECONDS_PER_WORD, (i + 1) * SECONDS_PER_WORD) for i in range(count)]

    @staticmethod
    def word(index, corrected):
        first, final = SCRIPT[index % len(SCRIPT)]
        return final if corrected else first


class ScriptedEngine:
    """Stand-in for the real engine; there is no model to load."""

    def languages(self):
        """It pretends to know all the languages of the page."""
        return ["ar", "en", "ur"]

    def notices(self):
        """It does not even know which language it hears."""
        return False

    def open(self, language="ar", expected=(), others=None):
        """Start a new recording. The script is Arabic, whatever is asked for or expected."""
        return ScriptedSession()
