"""Recorded clips from testdata/, cut up as the browser would send them."""
import json
import wave
from pathlib import Path

import numpy as np

TESTDATA = Path(__file__).resolve().parents[2] / "testdata"
CHUNK = 320  # 20 ms


def read_clip(clip_id: str, manifest: str = "manifest.jsonl") -> tuple[np.ndarray, str]:
    """One recorded clip and its transcript."""
    for line in (TESTDATA / "speech" / manifest).read_text().splitlines():
        entry = json.loads(line)
        if entry["id"] == clip_id:
            with wave.open(str(TESTDATA / entry["file"])) as recording:
                pcm = np.frombuffer(recording.readframes(recording.getnframes()), "<i2")
            return pcm.astype(np.float32) / 32768, entry.get("transcript") or ""
    raise KeyError(clip_id)


def chunks(audio: np.ndarray):
    """The clip as the browser would send it."""
    for start in range(0, len(audio), CHUNK):
        yield audio[start:start + CHUNK]
