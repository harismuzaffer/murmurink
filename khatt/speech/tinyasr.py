"""Live recognition with TinyASR, through its C interface (models/speech/tinyasr/source/include/tinyasr.h)."""
import ctypes
import json
import os
import threading
import weakref
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from khatt.speech import SAMPLE_RATE, Transcript
from khatt.speech.settling import Settler, Word
from khatt.speech.setup import FOLDER, LIBRARY, PACKS, installed, languages

ARABIC = "ar"  # its pack also has dialect codes such as ar-EG
THREADS = min(4, os.cpu_count() or 1)  # more were not faster on 8 cores
DEFAULT_BEAM = 0
EXPECTED_BONUS = 1.25  # how much an expected phrase is preferred; the measurements are in docs/tickets/S3.md
ERROR_LENGTH = 512

Pointer, String, Size = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t
SIGNATURES = {
    "tinyasr_load_file": (Pointer, [String, String, String, Size]),
    "tinyasr_free": (None, [Pointer]),
    "tinyasr_set_threads": (None, [Pointer, ctypes.c_uint32]),
    "tinyasr_session_new": (Pointer, [Pointer, String, Pointer, ctypes.c_uint32, ctypes.c_int, String, Size]),
    "tinyasr_session_set_phrases": (None, [Pointer, String, ctypes.c_float]),
    "tinyasr_session_push": (String, [Pointer, Pointer, Size]),
    "tinyasr_session_finish": (String, [Pointer]),
    "tinyasr_session_free": (None, [Pointer]),
}


class SpeechError(Exception):
    """The recogniser could not start or continue."""


def load_library(folder: Path) -> ctypes.CDLL:
    """Open the library and declare its functions, so that wrong arguments fail loudly."""
    library = ctypes.CDLL(str(folder / LIBRARY))
    for name, (result, arguments) in SIGNATURES.items():
        function = getattr(library, name)
        function.restype, function.argtypes = result, arguments
    return library


class Model:
    """One loaded language pack. Its memory is freed when nothing uses it any more."""

    def __init__(self, library: ctypes.CDLL, folder: Path, language: str):
        self.library = library
        self.language = language
        error = ctypes.create_string_buffer(ERROR_LENGTH)
        self.handle = library.tinyasr_load_file(
            str(folder / PACKS[language]).encode(), str(folder / "silero_vad.onnx").encode(), error, ERROR_LENGTH)
        if not self.handle:
            raise SpeechError(f"The speech model could not be loaded: {error.value.decode()}")
        weakref.finalize(self, library.tinyasr_free, self.handle)
        library.tinyasr_set_threads(self.handle, THREADS)


class TinyEngine:
    """The recogniser. Arabic is loaded at once, another language when somebody first speaks it."""

    def __init__(self, folder: Path = FOLDER):
        if not installed(folder):
            state = "too old for this version of Khatt" if (folder / LIBRARY).exists() else "not installed"
            raise SpeechError(f"The speech recogniser is {state}. Run: uv run python -m khatt.speech.setup")
        self.folder = folder
        self.library = load_library(folder)
        self.arabic = Model(self.library, folder, ARABIC)
        self.other: Model | None = None  # only the last one used is kept, to save memory
        self.loading = threading.Lock()  # recordings start on different threads

    def languages(self) -> list[str]:
        """Codes of the installed languages."""
        return languages(self.folder)

    def open(self, language: str = ARABIC, expected: Sequence[str] = ()) -> "TinySession":
        """Start a new recording. `expected` are names and phrases that are likely, spelled as they should be written."""
        return TinySession(self.model(language), expected)

    def model(self, language: str) -> Model:
        """The pack of a language, loaded if necessary."""
        if language == ARABIC:
            return self.arabic
        if language not in self.languages():
            raise SpeechError(f"The language {language!r} is not installed. Run: uv run python -m khatt.speech.setup")
        with self.loading:
            if self.other is None or self.other.language != language:
                self.other = None  # first, so that two of them are never in memory together
                self.other = Model(self.library, self.folder, language)
            return self.other


class TinySession:
    """One recording. TinyASR sends events; this keeps the words they describe."""

    def __init__(self, model: Model, expected: Sequence[str] = ()):
        self.model = model  # keeps the shared model alive
        self.library = model.library
        error = ctypes.create_string_buffer(ERROR_LENGTH)
        self.handle = self.library.tinyasr_session_new(
            model.handle, model.language.encode(), None, DEFAULT_BEAM, 0, error, ERROR_LENGTH)
        if not self.handle:
            raise SpeechError(f"A recording could not be started: {error.value.decode()}")
        weakref.finalize(self, self.library.tinyasr_session_free, self.handle)
        if expected:
            lines = "\n".join(expected).encode()
            self.library.tinyasr_session_set_phrases(self.handle, lines, EXPECTED_BONUS)
        self.settler = Settler()
        self.committed: list[Word] = []  # TinyASR never changes these again
        self.live: list[Word] = []
        self.samples = 0
        self.last = Transcript()
        self.finished = False

    def feed(self, pcm: np.ndarray) -> Transcript | None:
        """Take float32 samples; return the new transcript, or None if no word changed."""
        if self.finished:
            raise SpeechError("This recording is already finished")
        pcm = np.ascontiguousarray(pcm, dtype=np.float32)
        self.samples += len(pcm)
        self._apply(self.library.tinyasr_session_push(self.handle, pcm.ctypes.data_as(Pointer), len(pcm)))
        # Even without news from TinyASR, passing time can settle or reveal a word.
        transcript = self.settler.update(self.samples / SAMPLE_RATE, self.committed + self.live, len(self.committed))
        if transcript == self.last:
            return None
        self.last = transcript
        return transcript

    def finish(self) -> Transcript:
        """End the recording and settle every word."""
        if not self.finished:
            self.finished = True
            self._apply(self.library.tinyasr_session_finish(self.handle))
            self.last = self.settler.finish(self.committed + self.live)
        return self.last

    def _apply(self, events: bytes | None) -> None:
        for event in json.loads(events or b"[]"):
            # A commit has "words"; a partial has "open" (re-read) and "tail" (first guess).
            heard = event.get("words", []) + event.get("open", []) + event.get("tail", [])
            words = [Word(word["text"], word["start"], word["end"]) for word in heard]
            if event["type"] == "commit":
                self.committed += words
                self.live = []
            elif event["type"] == "partial":
                self.live = words
