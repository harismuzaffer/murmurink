"""Where does the time from stop to final text go? Dev clips at real speaking speed.

Like the server, audio that arrives while the engine is working is fed together on the next call.
Usage (from the project folder): PYTHONPATH=. python experiments/speech/finish_time.py CLIPS BUSY_PROCESSES
"""
import multiprocessing
import sys
import time

import jiwer
import numpy as np

import data
from murmurink.speech import tinyasr
from textnorm import normalise


def burn():
    while True:
        pass


def busy(count):
    """Load the CPU with endless loops until this program ends."""
    for _ in range(count):
        multiprocessing.Process(target=burn, daemon=True).start()


def play(engine, audio):
    """Returns (ms of work left at the stop, ms in finish, longest single feed ms, text)."""
    session, began, done, slowest = engine.open(), time.perf_counter(), 0, 0
    while done < len(audio):
        ready = min(len(audio), int((time.perf_counter() - began) * data.RATE))
        if ready <= done:
            time.sleep(0.002)
            continue
        start = time.perf_counter()
        session.feed(audio[done:ready])
        slowest = max(slowest, time.perf_counter() - start)
        done = ready
    fed = time.perf_counter()
    text = " ".join(session.finish().settled)
    return 1000 * (fed - began - len(audio) / data.RATE), 1000 * (time.perf_counter() - fed), 1000 * slowest, text


def main():
    clips = data.load("dev", int(sys.argv[1]))
    busy(int(sys.argv[2]))
    for beam, threads in ((4, 4), (1, 4), (1, 2)):
        tinyasr.DEFAULT_BEAM, tinyasr.THREADS = beam, threads
        engine = tinyasr.TinyEngine()
        rows = [play(engine, audio) for _, audio, _ in clips]
        left, finish, slowest = (np.array([r[i] for r in rows]) for i in range(3))
        wer = 100 * jiwer.wer([normalise(c[2], True) for c in clips], [normalise(r[3], True) for r in rows])
        print(f"busy {sys.argv[2]} beam {beam} threads {threads}: stop to final median {np.median(left + finish):.0f} max {max(left + finish):.0f} ms "
              f"= waiting audio {np.median(left):.0f}/{max(left):.0f} + finish {np.median(finish):.0f}/{max(finish):.0f}; slowest feed {max(slowest):.0f}; WER {wer:.1f}", flush=True)


if __name__ == "__main__":
    main()
