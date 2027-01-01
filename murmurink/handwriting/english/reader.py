"""The reader of English handwriting. Like the Arabic one it tells where each letter is and how readable it is.

Only learning uses it. It is the small text reader of PP-OCRv6; `convert.py` makes the file read here.
"""
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime

from murmurink.handwriting.installed import FOLDERS
from murmurink.handwriting.reader import FLATTEST, THREADS

MODEL_FOLDER = FOLDERS["en"]
MODEL_FILE, LETTERS_FILE = "reader.onnx", "letters.json"
PUNCTUATION = ".,;:!?'\"-()&"
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" + PUNCTUATION
HEIGHT = 48
STRETCH = 1.6  # joined writing is cut best when it is widened by this much
STEP = 8  # columns of the widened picture for each row of the scores


class EnglishReader:
    """Reads ink pictures: height x width arrays, 0 for paper and 1 for ink."""

    def __init__(self, folder: Path = MODEL_FOLDER):
        if not (folder / MODEL_FILE).exists():
            raise FileNotFoundError(f"The reader for English handwriting is missing in {folder}. "
                                    "Run once: uv run python -m murmurink.handwriting.download")
        cv2.setNumThreads(1)  # its own pool of one thread per core would compete with the reader's
        self.letters = json.loads((folder / LETTERS_FILE).read_text("utf-8"))  # the first one is "no letter"
        self.ids = {letter: number for number, letter in enumerate(self.letters)}
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = min(3, THREADS)
        options.log_severity_level = 3  # it warns about sizes that the file does not state
        options.enable_mem_pattern = False  # a plan of the memory for each width; nearly every line has its own
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = onnxruntime.InferenceSession(str(folder / MODEL_FILE), options, providers=["CPUExecutionProvider"])

    def scores(self, ink: np.ndarray) -> tuple[np.ndarray, float]:
        """Log-probabilities (steps x letters, from left to right) and picture columns per step."""
        missing = max(0, ink.shape[1] // FLATTEST - ink.shape[0])  # see FLATTEST
        ink = np.pad(ink.astype(np.float32), ((missing // 2, missing - missing // 2), (0, 0)))
        height, width = ink.shape
        columns = max(HEIGHT, round(width * HEIGHT / height * STRETCH))
        how = cv2.INTER_AREA if height > HEIGHT else cv2.INTER_CUBIC
        steps = -(-columns // STEP)
        line = np.zeros((HEIGHT, steps * STEP), np.float32)
        line[:, :columns] = np.clip(cv2.resize(ink, (columns, HEIGHT), interpolation=how), 0, 1)
        chances = np.maximum(self.run(line), 1e-7)
        # Only letters that English uses were kept, so what is left must add up to one again.
        return np.log(chances / chances.sum(1, keepdims=True)), STEP * width / columns

    def run(self, line: np.ndarray, options: onnxruntime.RunOptions | None = None) -> np.ndarray:
        """Run the network on one line. It wants three equal colours, with paper 1 and ink -1."""
        return self.session.run(None, {"x": np.repeat((1 - 2 * line)[None, None], 3, 1)}, options)[0][0]

    def give_back_memory(self) -> None:
        """Drop the working memory, which is otherwise kept for the next line."""
        options = onnxruntime.RunOptions()
        options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
        self.run(np.zeros((HEIGHT, 64), np.float32), options)

    def read(self, scores: np.ndarray) -> str:
        """The most likely text, without knowing what it should be."""
        best = scores.argmax(1)
        fresh = np.r_[True, best[1:] != best[:-1]]
        return "".join(self.letters[number] for number in best[fresh].tolist())

    def characters(self, text: str) -> list[int]:
        """Model ids; a character the model does not know counts as a space."""
        return [self.ids.get(c, self.ids[" "]) for c in text]
