"""Feed clips at real speaking speed and time when words appear.

Usage: realtime.py ENGINE TESTSET COUNT [THREADS]

The clock is real: each microphone chunk (MIC_MS, default 20 ms) is handed over only once it would have been
recorded. If the engine falls behind, the delay shows up in the numbers.
Word end times come from faster-whisper turbo word timestamps (cached), so a
word's latency is (moment it is first shown correctly) - (moment it was spoken).
"""
import json
import os
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

import jiwer
import numpy as np
import psutil

import data
import engines
from textnorm import normalise

HERE = Path(__file__).parent
CHUNK = int(os.environ.get("MIC_MS", 20)) * 16  # size of one microphone delivery


def busy_cores(seconds: float = 1.5) -> float:
    """How many CPU cores the whole machine is using right now."""
    return psutil.cpu_percent(interval=seconds) / 100 * psutil.cpu_count()


def wait_for_quiet(limit: float, patience: float) -> None:
    """Wait until other programs leave the CPU mostly free, or patience runs out."""
    give_up = time.monotonic() + patience
    while time.monotonic() < give_up and busy_cores() > limit:
        time.sleep(3)


def words(text: str) -> list[str]:
    return normalise(text, True).split()


def word_times(testset: str, count: int, clips) -> dict:
    """Return {clip id: [(word, end second), ...]}, computed once per test set."""
    cache = HERE / "results" / f"align_{testset}_{count}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    from faster_whisper import WhisperModel

    model = WhisperModel(str(data.MODELS / "whisper-turbo"), device="cpu", compute_type="int8", cpu_threads=8)
    result = {}
    for clip_id, audio, _ in clips:
        segments, _ = model.transcribe(audio, language="ar", word_timestamps=True, beam_size=1)
        result[clip_id] = [(piece, w.end) for s in segments for w in s.words for piece in words(w.word)]
    cache.write_text(json.dumps(result, ensure_ascii=False))
    return result


def speech_bounds(audio: np.ndarray) -> tuple[float, float]:
    """First and last second whose 30 ms energy is within 30 dB of the loud parts."""
    frames = audio[:len(audio) // 480 * 480].reshape(-1, 480)
    level = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-12)
    loud = np.flatnonzero(level > np.percentile(level, 95) - 30)
    return loud[0] * 0.03, (loud[-1] + 1) * 0.03


def play(engine, audio: np.ndarray):
    """Stream one clip in real time; return updates, final text and final delay."""
    engine.start()
    updates, shown = [], []
    began = time.perf_counter()
    for i in range(0, len(audio), CHUNK):
        arrives = began + min(i + CHUNK, len(audio)) / data.RATE
        time.sleep(max(0, arrives - time.perf_counter()))
        text = words(engine.feed(audio[i:i + CHUNK]))
        if text != shown:
            shown = text
            updates.append((time.perf_counter() - began, text))
    stopped = began + len(audio) / data.RATE
    final = words(engine.finish())
    return updates, final, time.perf_counter() - stopped


def changed_words(before: list[str], after: list[str]) -> int:
    """Count shown words that later disappear or differ; a last word that only grew is not a change."""
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    kept = sum(block.size for block in matcher.get_matching_blocks())
    grew = 0
    if before and before[-1] not in after[-3:]:
        grew = any(word.startswith(before[-1]) for word in after[-3:])
    return len(before) - kept - int(grew)


def latencies(updates, final, final_time, aligned, whole: bool = True) -> list[float]:
    """Delay per word between the end of the spoken word and its first appearance.

    whole=True waits for the complete word; whole=False accepts its first letters.
    """
    def visible(word, text, index):
        near = text[max(0, index - 1):index + 2]
        return word in near if whole else any(word.startswith(part) for part in near)

    matcher = SequenceMatcher(None, final, [w for w, _ in aligned], autojunk=False)
    delays = []
    for a, b, size in matcher.get_matching_blocks():
        for k in range(size):
            index = a + k
            when = next((t for t, text in updates if visible(final[index], text, index)), final_time)
            delays.append(when - aligned[b + k][1])
    return delays


def main():
    name, testset, count = sys.argv[1], sys.argv[2], int(sys.argv[3])
    threads = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    clips = data.load(testset, count)
    aligned = word_times(testset, count, clips)
    me = psutil.Process()
    engine = engines.build(name, threads)
    engine.start(); engine.feed(np.zeros(16000, np.float32)); engine.finish()  # warm up

    delays, starts, first, finals, revised, total, last_change, details = [], [], [], [], 0, 0, 0, []
    # QUIET=1.5 makes each clip wait for a quiet machine; without it, load is only recorded.
    quiet = float(os.environ.get("QUIET", 0))
    busy = own = wall = 0.0
    for clip_id, audio, reference in clips:
        begin, end = speech_bounds(audio)
        audio = audio[:int((end + 0.1) * data.RATE)]  # the user stops 100 ms after the last sound
        if quiet:
            wait_for_quiet(quiet, patience=45)
        cpu_before, own_before, began = psutil.cpu_times(), sum(me.cpu_times()[:2]), time.perf_counter()
        updates, final, final_delay = play(engine, audio)
        wall += time.perf_counter() - began
        cpu_after = psutil.cpu_times()
        clip_busy = sum(getattr(cpu_after, f) - getattr(cpu_before, f) for f in ("user", "system", "nice"))
        clip_own = sum(me.cpu_times()[:2]) - own_before
        busy, own = busy + clip_busy, own + clip_own
        length = len(audio) / data.RATE
        delays += latencies(updates, final, length + final_delay, aligned[clip_id])
        starts += latencies(updates, final, length + final_delay, aligned[clip_id], whole=False)
        first.append((updates[0][0] if updates else length + final_delay) - begin)
        finals.append(final_delay)
        states = [text for _, text in updates]
        revised += sum(changed_words(a, b) for a, b in zip(states, states[1:]))
        last_change += changed_words(states[-1], final) if states else 0
        total += len(final)
        details.append({"id": clip_id, "ref": reference, "final": " ".join(final), "final_delay": final_delay,
                        "other_cores": round((clip_busy - clip_own) / (time.perf_counter() - began), 1),
                        "updates": [(round(t, 3), " ".join(x)) for t, x in updates]})
    def error_rate(texts):
        """Folded word error rate; one side is what the user saw, the other the reference."""
        return round(100 * jiwer.wer([normalise(d["ref"], True) for d in details], list(texts)), 1)

    pct = lambda values, q: round(1000 * float(np.percentile(values, q)))
    result = {"engine": name, "set": testset, "clips": len(clips), "threads": threads, "mic_ms": CHUNK // 16,
              "knobs": {k[6:]: v for k, v in os.environ.items() if k.startswith("KHATT_")},
              "word_ms_p50": pct(delays, 50), "word_ms_p95": pct(delays, 95), "word_start_ms_p50": pct(starts, 50), "word_start_ms_p95": pct(starts, 95), "words_timed": len(delays),
              "first_text_after_speech_onset_ms_p50": pct(first, 50),
              "final_ms_p50": pct(finals, 50), "final_ms_p95": pct(finals, 95), "final_ms_max": pct(finals, 100),
              "wer_live": error_rate(d["updates"][-1][1] if d["updates"] else "" for d in details),
              "wer_final": error_rate(d["final"] for d in details), "revised_pct": round(100 * revised / total, 1), "final_pass_changed_pct": round(100 * last_change / total, 1),
              "own_cores": round(own / wall, 2), "other_cores": round((busy - own) / wall, 2),
              "rss_mb": round(me.memory_info().rss / 1e6)}
    label = "".join(f"_{k.lower()}{v}" for k, v in result["knobs"].items())
    (HERE / "results" / f"rt_{name}_{testset}_{count}_t{threads}_mic{CHUNK // 16}{label}.json").write_text(
        json.dumps({"summary": result, "clips": details}, ensure_ascii=False, indent=1))
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
