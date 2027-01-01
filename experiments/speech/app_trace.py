"""Record what TinyASR says over time, at real speaking speed, so settling rules can be replayed.

Usage (from the project folder): PYTHONPATH=. python experiments/speech/app_trace.py SET COUNT LABEL [BUSY_PROCESSES [FOLDER]]
FOLDER holds another build of the recogniser, to compare with the installed one.
"""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

import data
from murmurink.speech import settling
from murmurink.speech.setup import FOLDER
from murmurink.speech.tinyasr import TinyEngine
from finish_time import busy

CHUNK = 320


class Recorder(settling.Settler):
    """Passes words through unchanged, and keeps them with the time each arrived."""

    def __init__(self):
        super().__init__()
        self.rows, self.before = [], None

    def update(self, now, words, committed=0):
        if (words, committed) != self.before:
            self.before = (words, committed)
            self.rows.append([time.perf_counter() - self.began, now, committed, [[w.text, w.start, w.end] for w in words]])
        return super().update(now, words, committed)


busy(int(sys.argv[4]) if sys.argv[4:] else 0)
engine = TinyEngine(Path(sys.argv[5]) if sys.argv[5:] else FOLDER)
result = []
for clip_id, audio, reference in data.load(sys.argv[1], int(sys.argv[2])):
    session = engine.open()
    recorder = session.settler = Recorder()
    began = recorder.began = time.perf_counter()
    behind, memory, walls, done = [], [], [], 0
    while done < len(audio):
        # Like the server: everything that arrived during the last call goes into the next one.
        ready = min(len(audio), int((time.perf_counter() - began) * data.RATE) // CHUNK * CHUNK)
        if len(audio) - ready < CHUNK and time.perf_counter() - began >= len(audio) / data.RATE:
            ready = len(audio)
        if ready <= done:
            time.sleep(0.002)
            continue
        session.feed(audio[done:ready])
        done = ready
        walls.append([time.perf_counter() - began, done / data.RATE])
        behind.append(walls[-1][0] - walls[-1][1])
        if len(memory) <= done // (data.RATE * 30):
            memory.append(int(open("/proc/self/statm").read().split()[1]) * 4096 // 10 ** 6)
    spans = [[b for b, (_, at) in zip(behind, walls) if at // 30 == part] for part in range(int(len(audio) / data.RATE // 30) + 1)]
    stopped = time.perf_counter()
    final = session.finish()
    result.append({"id": clip_id, "ref": reference, "rows": recorder.rows, "walls": walls, "seconds": len(audio) / data.RATE,
                   "final_words": [[w.text, w.start, w.end] for w in session.committed],
                   "finish_ms": 1000 * (time.perf_counter() - stopped), "memory_mb": memory,
                   "behind_ms_p95_by_30s": [round(1000 * float(np.percentile(part, 95))) for part in spans if part]})
    print(clip_id, round(len(audio) / data.RATE), "s; behind p95 per 30 s:", result[-1]["behind_ms_p95_by_30s"],
          "memory MB:", memory, "stop to final ms:", round(1000 * behind[-1] + result[-1]["finish_ms"]), "load:", os.getloadavg()[0], flush=True)
path = os.path.join(os.path.dirname(__file__), "results", f"trace_{sys.argv[1]}_{sys.argv[2]}_{sys.argv[3]}.json")
json.dump(result, open(path, "w"), ensure_ascii=False)
