"""Live recognition with TinyASR, through its C interface (models/speech/tinyasr/source/include/tinyasr.h)."""
import ctypes
import json
import os
import weakref
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np

from murmurink.speech import SAMPLE_RATE, Transcript
from murmurink.speech.noticing import Judge, NoticingSession
from murmurink.speech.settling import Settler, Word
from murmurink.speech.setup import FOLDER, LIBRARY, PACKS, detector, installed, languages

ARABIC = "ar"  # its pack also has dialect codes such as ar-EG
THREADS = min(4, os.cpu_count() or 1)  # more were not faster on 8 cores
DEFAULT_BEAM = 0
EXPECTED_BONUS = 1.25  # how much an expected phrase is preferred; the measurements are in docs/tickets/S3.md
ERROR_LENGTH = 512
TRY_LENGTH = 1 << 16  # bytes; more than a few seconds of speech can fill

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
    "tinyasr_try": (Size, [Pointer, String, Pointer, Size, Pointer, Size]),
    "tinylid_load": (Pointer, [String, Size]),
    "tinylid_free": (None, [Pointer]),
    "tinylid_set_threads": (None, [Pointer, ctypes.c_uint32]),
    "tinylid_set_vad": (ctypes.c_int32, [Pointer, String, Size]),
    "tinylid_speech": (ctypes.c_int64, [Pointer, Pointer, Size, Pointer]),
    "tinylid_num_languages": (ctypes.c_uint32, [Pointer]),
    "tinylid_language": (String, [Pointer, ctypes.c_uint32]),
    "tinylid_predict_parallel": (ctypes.c_int32, [Pointer, Pointer, Size, ctypes.c_uint32, ctypes.c_int32, Pointer]),
    "tinylid_restrict": (ctypes.c_int32, [Pointer, Pointer, String, Pointer]),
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

    def try_on(self, sound: np.ndarray) -> list[tuple[str, float]]:
        """Read a short sound once: the pieces of its words, and the logarithm of how likely each of them is."""
        lines = ctypes.create_string_buffer(TRY_LENGTH)
        length = self.library.tinyasr_try(self.handle, self.language.encode(), address(sound), len(sound), lines, TRY_LENGTH)
        rows = [line.rsplit("\t", 1) for line in lines.raw[:length].decode(errors="ignore").splitlines()]
        return [(piece, float(likely)) for piece, likely in rows]


class Detector:
    """tinylid, a small model that names the language of a sound."""

    def __init__(self, library: ctypes.CDLL, folder: Path):
        self.library = library
        model, voice = detector(folder).read_bytes(), (folder / "silero_vad.onnx").read_bytes()
        self.handle = library.tinylid_load(model, len(model))
        if not self.handle or library.tinylid_set_vad(self.handle, voice, len(voice)):
            raise SpeechError("The model that notices another language could not be loaded")
        weakref.finalize(self, library.tinylid_free, self.handle)
        library.tinylid_set_threads(self.handle, THREADS)
        count = library.tinylid_num_languages(self.handle)
        self.languages = [library.tinylid_language(self.handle, i).decode() for i in range(count)]

    def speech(self, sound: np.ndarray) -> np.ndarray:
        """Only the parts of a sound in which somebody speaks."""
        spoken = np.zeros(len(sound), np.float32)
        length = self.library.tinylid_speech(self.handle, address(sound), len(sound), address(spoken))
        return spoken[:max(0, length)]

    def chances(self, sound: np.ndarray, languages: Sequence[str]) -> dict[str, float]:
        """How likely each of these languages is for this speech. Together they are 1, or 0 if none of them fits."""
        found = np.zeros(len(self.languages), np.float32)
        self.library.tinylid_predict_parallel(self.handle, address(sound), len(sound), SAMPLE_RATE, 0, address(found))
        self.library.tinylid_restrict(self.handle, address(found), ",".join(languages).encode(), address(found))
        chances = {language: float(found[self.languages.index(language)]) for language in languages}
        total = sum(chances.values()) or 1
        return {language: chance / total for language, chance in chances.items()}


def address(sound: np.ndarray) -> Pointer:
    """Where the samples are, for the library. They must be float32, one after the other."""
    return sound.ctypes.data_as(Pointer)


class TinyEngine:
    """The recogniser. All languages are loaded at once, because any of them may be spoken next."""

    def __init__(self, folder: Path = FOLDER):
        if not installed(folder):
            state = "too old for this version of Murmurink" if (folder / LIBRARY).exists() else "not installed"
            raise SpeechError(f"The speech recogniser is {state}. Run: uv run python -m murmurink.speech.setup")
        self.folder = folder
        self.library = load_library(folder)
        self.models = {language: Model(self.library, folder, language) for language in self.languages()}
        self.detector = Detector(self.library, folder) if detector(folder).exists() else None

    def languages(self) -> list[str]:
        """Codes of the installed languages."""
        return languages(self.folder)

    def notices(self) -> bool:
        """Whether it can notice that the speaker goes over to another language."""
        return self.detector is not None and len(self.models) > 1

    def open(self, language: str = ARABIC, expected: Sequence[str] = (),
             others: Mapping[str, Sequence[str]] | None = None) -> "TinySession | NoticingSession":
        """Start a new recording. `expected` are names and phrases that are likely, spelled as they should be written.
        With `others`, languages and what is expected in each, the recording follows the speaker into those."""
        if not others or not self.notices():
            return TinySession(Reader(self.model(language), expected))
        expected = {**others, language: expected}
        judge = Judge(self.detector, {one: self.model(one).try_on for one in expected})
        return NoticingSession(language, lambda one, start=0.0: Reader(self.model(one), expected[one], start), judge)

    def model(self, language: str) -> Model:
        """The pack of a language."""
        if language not in self.models:
            raise SpeechError(f"The language {language!r} is not installed. Run: uv run python -m murmurink.speech.setup")
        return self.models[language]


class Reader:
    """Reads a recording in one language, from second `start` of it on. TinyASR sends events; this keeps the words
    they describe."""

    def __init__(self, model: Model, expected: Sequence[str] = (), start: float = 0.0):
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
        self.start = start
        self.committed: list[Word] = []  # TinyASR never changes these again
        self.live: list[Word] = []

    @property
    def words(self) -> list[Word]:
        """All words so far."""
        return self.committed + self.live

    def push(self, pcm: np.ndarray) -> None:
        """Take float32 samples that follow the ones before."""
        self._apply(self.library.tinyasr_session_push(self.handle, address(pcm), len(pcm)))

    def finish(self) -> None:
        """No more samples come."""
        self._apply(self.library.tinyasr_session_finish(self.handle))

    def _apply(self, events: bytes | None) -> None:
        for event in json.loads(events or b"[]"):
            # A commit has "words"; a partial has "open" (re-read) and "tail" (first guess).
            heard = event.get("words", []) + event.get("open", []) + event.get("tail", [])
            words = [Word(word["text"], self.start + word["start"], self.start + word["end"], self.model.language)
                     for word in heard]
            if event["type"] == "commit":
                self.committed += words
                self.live = []
            elif event["type"] == "partial":
                self.live = words


class TinySession:
    """One recording in one language."""

    def __init__(self, reader: Reader):
        self.reader = reader
        self.settler = Settler()
        self.samples = 0
        self.last = Transcript()
        self.finished = False

    def feed(self, pcm: np.ndarray) -> Transcript | None:
        """Take float32 samples; return the new transcript, or None if no word changed."""
        if self.finished:
            raise SpeechError("This recording is already finished")
        pcm = np.ascontiguousarray(pcm, dtype=np.float32)
        self.samples += len(pcm)
        self.reader.push(pcm)
        # Even without news from TinyASR, passing time can settle or reveal a word.
        transcript = self.settler.update(self.samples / SAMPLE_RATE, self.reader.words, len(self.reader.committed))
        if transcript == self.last:
            return None
        self.last = transcript
        return transcript

    def finish(self) -> Transcript:
        """End the recording and settle every word."""
        if not self.finished:
            self.finished = True
            self.reader.finish()
            self.last = self.settler.finish(self.reader.words)
        return self.last
