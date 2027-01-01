"""Can a loudness threshold keep background voices out without losing quiet speakers?

Usage (from the project folder): PYTHONPATH=. python experiments/speech/babble.py   (FLEURS dev clips)
"""
import jiwer
import numpy as np

import data
from app_check import recognise
from murmurink.speech.tinyasr import TinyEngine
from textnorm import normalise

RATE, CHUNK = data.RATE, 320
OPEN_FOR = 25  # chunks: 0.5 s


def scaled(audio, db):
    return (audio / np.sqrt((audio ** 2).mean() + 1e-12) * 10 ** (db / 20)).astype(np.float32)


def gated(audio, threshold):
    """Mute a chunk unless one in the last 0.5 s was louder than the threshold."""
    if threshold is None:
        return audio
    out, left = audio.copy(), 0
    for start in range(0, len(audio), CHUNK):
        level = 10 * np.log10((audio[start:start + CHUNK] ** 2).mean() + 1e-12)
        left = OPEN_FOR if level > threshold else left - 1
        if left <= 0:
            out[start:start + CHUNK] = 0
    return out


engine = TinyEngine()
clips = data.load("dev", 40)
speakers = clips[:6]
crowds = [sum(np.resize(a / a.std(), 15 * RATE) for _, a, _ in clips[first:first + 12]) for first in (10, 22)]
for threshold in (None, -45, -40, -35):
    texts = [recognise(engine, gated(scaled(a, -40), threshold)) for _, a, _ in speakers]
    wer = 100 * jiwer.wer([normalise(c[2], True) for c in speakers], [normalise(t, True) for t in texts])
    false = [len(recognise(engine, gated(scaled(crowd, db), threshold)).split()) for db in (-40, -50) for crowd in crowds]
    print(f"threshold {threshold}: quiet speaker (-40 dBFS) WER {wer:.1f}; false words from 12 voices at -40, -40, -50, -50: {false}", flush=True)
