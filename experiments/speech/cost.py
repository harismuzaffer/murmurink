"""Second-pass time by audio length, thread count and beam width."""
import sys
import time

import numpy as np

import data
import tinyasr_engine

audio = data.load("nopause", 1)[0][1]
for threads in (1, 2, 4, 6, 8):
    for beam in (1, 4):
        transcribe = tinyasr_engine.second_pass(threads, "ar", beam)
        row = []
        for seconds in (2, 4, 8, 16):
            times = []
            for _ in range(6):
                began = time.perf_counter()
                transcribe(audio[:seconds * 16000])
                times.append(1000 * (time.perf_counter() - began))
            row.append(f"{seconds}s:{np.median(times):.0f}ms")
        print(f"threads={threads} beam={beam}", *row, flush=True)
