"""Accuracy and offline speed: feed whole clips as fast as possible.

Usage: accuracy.py ENGINE TESTSET COUNT [THREADS]
"""
import json
import os
import sys
import time
from pathlib import Path

import jiwer
import psutil

import data
import engines
from textnorm import normalise


def main():
    name, testset, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
    threads = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    clips = data.load(testset, count)
    before = psutil.Process().memory_info().rss
    started = time.perf_counter()
    engine = engines.build(name, threads)
    load_seconds = time.perf_counter() - started

    rows, compute = [], 0.0
    for clip_id, audio, reference in clips:
        started = time.perf_counter()
        engine.start()
        for i in range(0, len(audio), 1600):
            engine.feed(audio[i:i + 1600])
        text = engine.finish()
        compute += time.perf_counter() - started
        rows.append({"id": clip_id, "ref": reference, "hyp": text})

    result = {"engine": name, "set": testset, "clips": len(rows), "threads": threads}
    for label, fold in (("strict", False), ("folded", True)):
        pairs = [(normalise(r["ref"], fold), normalise(r["hyp"], fold)) for r in rows]
        pairs = [p for p in pairs if p[0]]
        refs, hyps = zip(*pairs)
        result[f"wer_{label}"] = round(100 * jiwer.wer(list(refs), list(hyps)), 1)
        result[f"cer_{label}"] = round(100 * jiwer.cer(list(refs), list(hyps)), 1)
    seconds = sum(len(a) for _, a, _ in clips) / data.RATE
    result |= {"audio_s": round(seconds), "rtf": round(compute / seconds, 3),
               "load_s": round(load_seconds, 1), "load1": round(os.getloadavg()[0], 1),
               "model_rss_mb": round((psutil.Process().memory_info().rss - before) / 1e6)}
    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    (out / f"acc_{name}_{testset}_{count}_t{threads}.json").write_text(
        json.dumps({"summary": result, "rows": rows}, ensure_ascii=False, indent=1))
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
