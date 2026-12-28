"""Re-read saved real-time runs and measure flicker in terms a viewer would notice.

shown    first moment the correct whole word is on screen, after the word was spoken
settled  moment from which it is on screen and never changes again
flicker  words changed after being shown, per 100 words, split by position:
         "newest" = among the last 2 words on screen, "older" = further back

Usage: settle.py [--hold MILLISECONDS] RESULT.json...
With --hold the saved run is replayed through hold.Hold.
"""
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from hold import Hold

HERE = Path(__file__).parent


def matched(final: list[str], shown: list[str]) -> set[int]:
    """Positions in the final text whose word is already on screen, in order."""
    blocks = SequenceMatcher(None, final, shown, autojunk=False).get_matching_blocks()
    return {b.a + k for b in blocks for k in range(b.size)}


def replaced(before: list[str], after: list[str]) -> list[int]:
    """Distance from the end of each shown word that then changed; growing is not changing."""
    kept = matched(before, after)
    distances = []
    for index, word in enumerate(before):
        grew = index == len(before) - 1 and any(w.startswith(word) for w in after[-3:])
        if index not in kept and not grew:
            distances.append(len(before) - 1 - index)
    return distances


def replay(updates, seconds: float, stop: float):
    """What the screen would have shown with a hold; checked every 20 ms like the microphone loop."""
    hold, current, shown, result, pending = Hold(seconds), [], None, [], list(updates)
    for tick in range(int(stop * 50) + 1):
        now = tick * 0.02
        while pending and pending[0][0] <= now:
            current = pending.pop(0)[1]
        words = hold.update(now, current)
        if words != shown:
            shown = words
            result.append((now, words))
    return result


def analyse(path: Path, hold_ms: int = 0) -> str:
    saved = json.loads(path.read_text())
    summary = saved["summary"]
    aligned = json.loads((HERE / f"results/align_{summary['set']}_{summary['clips']}.json").read_text())
    shown, settled, newest, older, total = [], [], 0, 0, 0
    for clip in saved["clips"]:
        final = clip["final"].split()
        total += len(final)
        updates = [(t, text.split()) for t, text in clip["updates"]]
        if hold_ms:
            updates = replay(updates, hold_ms / 1000, updates[-1][0] if updates else 0)
        seen = [(t, matched(final, words)) for t, words in updates]
        end = (updates[-1][0] if updates else 0) + clip["final_delay"]
        for (_, a), (_, b) in zip(updates, updates[1:] + [(0, final)]):
            distances = replaced(a, b)
            newest += sum(d < 2 for d in distances)
            older += sum(d >= 2 for d in distances)
        spoken = aligned[clip["id"]]
        for block in SequenceMatcher(None, final, [w for w, _ in spoken], autojunk=False).get_matching_blocks():
            for k in range(block.size):
                index, stop = block.a + k, spoken[block.b + k][1]
                times = [t for t, words in seen if index in words]
                missing = [n for n, (_, words) in enumerate(seen) if index not in words]
                after = missing[-1] + 1 if missing else 0
                shown.append((times[0] if times else end) - stop)
                settled.append((seen[after][0] if after < len(seen) else end) - stop)
    q = lambda values, p: round(1000 * np.percentile(values, p))
    return (f"shown p50={q(shown, 50):4} p95={q(shown, 95):4} | settled p50={q(settled, 50):4} p95={q(settled, 95):4} | "
            f"flicker newest={100 * newest / total:5.1f} older={100 * older / total:5.1f} | WER live={summary.get('wer_live')} "
            f"final={summary.get('wer_final')} | final ms p95={summary.get('final_ms_p95')} own={summary['own_cores']} "
            f"other={summary['other_cores']} words={total}")


if __name__ == "__main__":
    arguments, hold = sys.argv[1:], 0
    if arguments[0] == "--hold":
        hold, arguments = int(arguments[1]), arguments[2:]
    for name in arguments:
        path = Path(name)
        print(path.stem.removeprefix("rt_"), "\n   ", analyse(path, hold))
