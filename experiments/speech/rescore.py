"""Print one accuracy table from every results/acc_*.json file.

"nodigit" keeps only clips whose reference and output contain no digits. Some
models write "1889" and others spell it out; both are right, but word error
rate counts the spelled-out form as many errors.
"""
import json
import sys
from pathlib import Path

import jiwer

from textnorm import normalise


def rates(rows, fold):
    pairs = [(normalise(r["ref"], fold), normalise(r["hyp"], fold)) for r in rows]
    refs, hyps = zip(*[p for p in pairs if p[0]])
    return 100 * jiwer.wer(list(refs), list(hyps)), 100 * jiwer.cer(list(refs), list(hyps))


def main():
    pattern = sys.argv[1] if len(sys.argv) > 1 else "acc_*"
    print("engine set clips | WER strict/folded | CER folded | nodigit n WER strict/folded | empty | rtf rss")
    for path in sorted(Path(__file__).parent.glob(f"results/{pattern}.json")):
        saved = json.loads(path.read_text())
        rows, s = saved["rows"], saved["summary"]
        plain = [r for r in rows if not any(c.isdigit() for c in r["ref"] + r["hyp"])]
        empty = sum(not r["hyp"].strip() for r in rows)
        (ws, _), (wf, cf) = rates(rows, False), rates(rows, True)
        (ps, _), (pf, _) = rates(plain, False), rates(plain, True)
        print(f"{s['engine']:15} {s['set']:6} {len(rows):3} | {ws:5.1f} {wf:5.1f} | {cf:5.1f} | "
              f"{len(plain):3} {ps:5.1f} {pf:5.1f} | {empty} | {s['rtf']} {s['model_rss_mb']}")


if __name__ == "__main__":
    main()
