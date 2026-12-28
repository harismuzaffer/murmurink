"""TinyASR through its C API (experiments/speech/third_party/tinyasr, commit 39021c5)."""
import ctypes
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
MODELS = Path("/home/tux/code/me/khatt/models/speech/tinyasr")

lib = ctypes.CDLL(str(HERE / "third_party/tinyasr/target/release/libtinyasr.so"))
P, S, N = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t
for name, result, arguments in (
        ("tinyasr_load_file", P, [S, S, S, N]), ("tinyasr_set_threads", None, [P, ctypes.c_uint32]),
        ("tinyasr_session_new", P, [P, S, P, ctypes.c_uint32, ctypes.c_int, S, N]),
        ("tinyasr_session_push", S, [P, P, N]), ("tinyasr_session_finish", S, [P]),
        ("tinyasr_session_free", None, [P]), ("tinyasr_file_new", P, [P, S, ctypes.c_uint32, S, N]),
        ("tinyasr_file_push", None, [P, P, N]), ("tinyasr_file_finish", None, [P]),
        ("tinyasr_file_next", S, [P]), ("tinyasr_file_free", None, [P])):
    function = getattr(lib, name)
    function.restype, function.argtypes = result, arguments


def _checked(pointer, error):
    if not pointer:
        raise RuntimeError(f"TinyASR: {error.value.decode()}")
    return pointer


def load(threads: int):
    error = ctypes.create_string_buffer(512)
    models = lib.tinyasr_load_file(str(MODELS / "ar.tzf").encode(), str(MODELS / "silero_vad.onnx").encode(), error, 512)
    lib.tinyasr_set_threads(_checked(models, error), threads)
    return models


def _pointer(audio: np.ndarray):
    audio = np.ascontiguousarray(audio, dtype=np.float32)
    return audio, audio.ctypes.data_as(P)


class TinyLive:
    """Live session. The text is: committed words + open re-decoded words + newest streamed words."""

    def __init__(self, threads: int, language: str = "ar", beam: int = 0):
        self.models, self.language, self.beam = load(threads), language.encode(), beam
        self.session = None

    def start(self):
        if self.session:
            lib.tinyasr_session_free(self.session)
        error = ctypes.create_string_buffer(512)
        self.session = _checked(lib.tinyasr_session_new(self.models, self.language, None, self.beam, 0, error, 512), error)
        self.final, self.open, self.tail = [], [], []

    def _apply(self, events: bytes) -> str:
        for event in json.loads(events or b"[]"):
            if event["type"] == "commit":
                self.final += [w["text"] for w in event["words"]]
                self.open, self.tail = [], []
            elif event["type"] == "partial":
                self.open = [w["text"] for w in event["open"]]
                self.tail = [w["text"] for w in event["tail"]]
        return " ".join(self.final + self.open + self.tail)

    def feed(self, chunk: np.ndarray) -> str:
        audio, pointer = _pointer(chunk)
        return self._apply(lib.tinyasr_session_push(self.session, pointer, len(audio)))

    def finish(self) -> str:
        return self._apply(lib.tinyasr_session_finish(self.session))


def second_pass(threads: int, language: str = "ar", beam: int = 0):
    """The full-context pass over a finished recording."""
    models = load(threads)

    def transcribe(audio: np.ndarray) -> str:
        error = ctypes.create_string_buffer(512)
        job = _checked(lib.tinyasr_file_new(models, language.encode(), beam, error, 512), error)
        audio, pointer = _pointer(audio)
        lib.tinyasr_file_push(job, pointer, len(audio))
        lib.tinyasr_file_finish(job)
        words = []
        while (piece := lib.tinyasr_file_next(job)) is not None:
            words += [w["text"] for w in json.loads(piece)]
        lib.tinyasr_file_free(job)
        return " ".join(words)

    return transcribe
