"""Compute time per encoder chunk for the streaming models at several thread counts."""
import sys
import time

import numpy as np

import data
import engines
from realtime import busy_cores, wait_for_quiet

audio = data.load("nopause", 1)[0][1][:10 * data.RATE]
for name in sys.argv[1:]:
    for threads in (1, 2, 4, 6, 8):
        engine = engines.build(name, threads)
        wait_for_quiet(1.5, patience=20)
        load = busy_cores()
        engine.start()
        times = []
        for i in range(0, len(audio), 320):  # 20 ms steps isolate single encoder chunks
            began = time.perf_counter()
            engine.feed(audio[i:i + 320])
            times.append(time.perf_counter() - began)
        chunks = [t for t in times if t > 0.01]
        print(f"{name} threads={threads} rtf={sum(times) / 10:.2f} chunk ms p50={1000 * np.median(chunks):.0f} "
              f"p95={1000 * np.percentile(chunks, 95):.0f} n={len(chunks)} busy cores before={load:.1f}", flush=True)
