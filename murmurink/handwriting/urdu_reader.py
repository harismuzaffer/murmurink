"""The reader for Urdu pages. The weights are loay/pg-ocr-urdu-v1 (Apache 2.0), which was made for printed Urdu.

It misreads about one letter in four of ordinary handwriting, but finds the letters of a known text well enough to cut them.
"""
import json
from pathlib import Path

import cv2
import numpy as np
import onnxruntime

from murmurink.handwriting.installed import FOLDERS
from murmurink.handwriting.reader import FLATTEST, MODEL_FILE, THREADS, Reader

MODEL_FOLDER = FOLDERS["ur"]
HEIGHT = 80
WIDEST = 2048  # it was trained on lines up to this width
STEP = 4  # columns for each row of its scores
ROOM = 0.2  # empty paper above and below, by the height of the line. Without it 25% of the letters were misread, with it 15%


class UrduReader(Reader):
    """Reads ink pictures like `Reader`, with the letters of Urdu."""

    height = HEIGHT

    def __init__(self, folder: Path = MODEL_FOLDER):
        if not (folder / MODEL_FILE).exists():
            raise FileNotFoundError(f"The reader for Urdu handwriting is missing in {folder}. "
                                    "Run once: uv run python -m murmurink.handwriting.download")
        cv2.setNumThreads(1)  # as in `Reader`
        characters = json.loads((folder / "vocab.json").read_text("utf-8"))["chars"]
        self.letters = dict(enumerate(characters, start=1))  # 0 is "no letter"
        self.ids = {letter: number for number, letter in self.letters.items()}
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = THREADS
        options.enable_mem_pattern = False
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = onnxruntime.InferenceSession(str(folder / MODEL_FILE), options, providers=["CPUExecutionProvider"])

    def scores(self, ink: np.ndarray) -> tuple[np.ndarray, float]:
        """Log-probabilities (steps x characters, from left to right) and picture columns per step."""
        missing = max(0, ink.shape[1] // FLATTEST - ink.shape[0])
        room = round(ROOM * ink.shape[0]) + missing // 2
        line = np.pad(ink.astype(np.float32), ((room, room), (0, 0)))
        height, width = line.shape
        steps = -(-max(16, min(WIDEST, round(width * HEIGHT / height))) // STEP)
        how = cv2.INTER_AREA if height > HEIGHT else cv2.INTER_CUBIC
        line = np.clip(cv2.resize(line, (steps * STEP, HEIGHT), interpolation=how), 0, 1)
        logp = self.run(1 - 2 * line[None, None], steps * STEP)
        return logp, width / len(logp)

    def run(self, pictures: np.ndarray, width: int, options: onnxruntime.RunOptions | None = None) -> np.ndarray:
        """Run the network on one picture. It has no need of the width, because the picture is not padded."""
        likeness = self.session.run(["logits"], {"image": pictures.astype(np.float32)}, options)[0][0].astype(np.float64)
        return likeness - np.logaddexp.reduce(likeness, 1, keepdims=True)
