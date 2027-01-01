"""Try showing and settling rules on recorded traces (app_trace.py), without running the recogniser again.

Usage (from the project folder): PYTHONPATH=. python experiments/speech/app_replay.py holds|rules SET_COUNT_LABEL [...]
"""
import json
import sys
from difflib import SequenceMatcher
from pathlib import Path

import jiwer
import numpy as np

from murmurink.speech.settling import Settler, Word
from settle import matched, replaced
from textnorm import normalise

RESULTS = Path(__file__).parent / "results"


def plain(words):
    """One comparable token per shown word; a mark alone gives an empty one."""
    return [normalise(word, True).replace(" ", "") for word in words]


class EveryWordWaits(Settler):
    """The first rule tried, for comparison: a word waits even when another follows it."""

    def _visible(self, now, words):
        steady = len(words)
        while steady and now - self.since[steady - 1] < self.show_after:
            steady -= 1
        self.shown = [word.text for word in words[:steady]] + self.shown[steady:len(words)]
        return list(self.shown)


def play(clip, rule, settler_type):
    """Every change of the screen: (wall time, settled words, all words)."""
    settler, rows, current, screens = settler_type(**rule), list(clip["rows"]), ([], 0), []
    for wall, now in clip["walls"]:
        while rows and rows[0][1] <= now + 1e-6:
            current = [Word(*w) for w in rows[0][3]], rows.pop(0)[2]
        out = settler.update(now, *current)
        state = (plain(out.settled), plain(out.settled + out.newest))
        if not screens or state != screens[-1][1:]:
            screens.append((wall, *state))
    out = settler.finish([Word(*w) for w in clip["final_words"]])
    screens.append((clip["walls"][-1][0] + clip["finish_ms"] / 1000, plain(out.settled), plain(out.settled)))
    return screens


def measure(clips, spoken, rule, settler_type=Settler):
    delay, right, settle, newest, older, total, wrong_settled = [], [], [], 0, 0, 0, 0
    refs, hyps = [], []
    for clip in clips:
        screens = play(clip, rule, settler_type)
        final = screens[-1][2]
        best = plain([w[0] for w in clip["final_words"]])
        refs.append(normalise(clip["ref"], True)); hyps.append(" ".join(w for w in final if w))
        wrong_settled += len(best) - len(matched(best, final))
        total += len(final)
        for (_, _, a), (_, _, b) in zip(screens, screens[1:]):
            distances = replaced(a, b)
            newest += sum(d < 2 for d in distances)
            older += sum(d >= 2 for d in distances)
        seen = [(t, matched(final, words), len(done)) for t, done, words in screens]
        for block in SequenceMatcher(None, final, [w for w, _ in spoken[clip["id"]]], autojunk=False).get_matching_blocks():
            for k in range(block.size):
                i, stop = block.a + k, spoken[clip["id"]][block.b + k][1]
                delay.append(next(t for t, words, _ in seen if i in words) - stop)
                last_missing = max((n for n, (_, words, _) in enumerate(seen) if i not in words), default=-1)
                right.append(seen[last_missing + 1][0] - stop)
                settle.append(next(t for t, _, done in seen if done > i) - stop)
    q = lambda v: "%4d /%5d" % tuple(1000 * np.percentile(v, [50, 95]))
    return (f"shown {q(delay)} | right from {q(right)} | settled {q(settle)} | changes {100 * newest / total:5.1f} + "
            f"{100 * older / total:4.1f} | WER {100 * jiwer.wer(refs, hyps):.1f} | lost by settling {100 * wrong_settled / total:.1f}%")


def main():
    clips, spoken = [], {}
    for name in sys.argv[2:]:
        clips += json.loads((RESULTS / f"trace_{name}.json").read_text())
        spoken |= json.loads((RESULTS / f"align_{name.rsplit('_', 1)[0]}.json").read_text())
    print("words timed against Whisper; ms median / p95; changes per 100 words, last two words + older")
    for hold in (0, .06, .1, .14):
        print(f"every new word waits {hold}:", measure(clips, spoken, dict(show_after=hold), EveryWordWaits))
    for hold in (.06, .1, .14, .2):
        print(f"last word waits {hold}:", measure(clips, spoken, dict(show_after=hold)))
    if sys.argv[1] == "rules":
        for after in (.5, .75, 1, 1.5, 2, 3):
            print(f"settle after {after}:", measure(clips, spoken, dict(settle_after=after)))


if __name__ == "__main__":
    main()
