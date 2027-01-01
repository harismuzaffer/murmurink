"""The app's engine: accuracy per language setting, and memory over one long recording. Not in real time.

Usage (from the project folder): PYTHONPATH=. python experiments/speech/app_check.py SET COUNT LANGUAGE [LANGUAGE ...]
                                 PYTHONPATH=. python experiments/speech/app_check.py memory
"""
import sys

import jiwer

import data
from murmurink.speech import tinyasr
from textnorm import normalise


def resident_mb():
    return int(open("/proc/self/statm").read().split()[1]) * 4096 / 1e6


def recognise(engine, audio, watch=None):
    session = engine.open()
    for start in range(0, len(audio), 320):
        session.feed(audio[start:start + 320])
        if watch and start % (data.RATE * 30) == 0:
            watch(start // data.RATE)
    return " ".join(session.finish().settled)


def main():
    engine = tinyasr.TinyEngine()
    if sys.argv[1] == "memory":
        _, audio, _ = data.load("devlong", 200)[0]
        for turn in (1, 2, 3):
            memory = []
            recognise(engine, audio, lambda second: memory.append(round(resident_mb(), 1)))
            print(f"recording {turn}, {len(audio) // data.RATE} s, MB every 30 s:", memory, flush=True)
        return
    clips = data.load(sys.argv[1], int(sys.argv[2]))
    for language in sys.argv[3:]:
        tinyasr.LANGUAGE = language.encode()
        texts = [recognise(engine, audio) for _, audio, _ in clips]
        rates = [100 * jiwer.wer([normalise(c[2], fold) for c in clips], [normalise(t, fold) for t in texts]) for fold in (True, False)]
        print(f"{sys.argv[1]} {len(clips)} clips, {language}: WER folded {rates[0]:.1f}, strict {rates[1]:.1f}", flush=True)


if __name__ == "__main__":
    main()
