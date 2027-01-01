"""The speech exam: score the finished recogniser on the test clips.

Usage: uv run python exam_speech.py run     recognise every clip and write testdata/speech/exam.jsonl
       uv run python exam_speech.py paced   the same in real time, waiting audio joined, to exam_paced.jsonl
       uv run python exam_speech.py score [FILE]

`run` feeds 20 ms pieces, the size the browser sends, as fast as the engine takes them. The engine is
then never behind, so the result repeats. `paced` follows the clock like a real recording.

Limits come from docs/TESTING.md and were set before the first run. Rates are "lenient" (see
text_metrics.py). Intervals are 95% bootstrap intervals over whole clips.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import soundfile

from text_metrics import edit_distance, normalise

PROJECT = Path(__file__).resolve().parent.parent
SPEECH = PROJECT / "testdata/speech"
RATE = 16000
PIECE = RATE // 50  # 20 ms
DRAWS = 5000


def recognise(engine, samples, paced):
    """Return the final words, how often settled words changed, and the text just before the stop."""
    session = engine.open()
    settled, broken, live = [], 0, []
    position, started = 0, time.monotonic()
    while position < len(samples):
        end = position + PIECE
        if paced:
            time.sleep(max(0.0, end / RATE - (time.monotonic() - started)))
            # Everything recorded meanwhile goes in one call, as docs/tickets/B1.md asks.
            end = max(end, int((time.monotonic() - started) * RATE) // PIECE * PIECE)
        transcript = session.feed(samples[position:end])
        position = end
        if transcript is not None:
            broken += transcript.settled[:len(settled)] != settled
            settled = transcript.settled
            live = transcript.settled + transcript.newest
    final = session.finish()
    broken += final.settled[:len(settled)] != settled
    return final.settled, broken, live


def run(paced):
    """Recognise every clip of the manifest."""
    sys.path.insert(0, str(PROJECT))
    from murmurink.speech.tinyasr import TinyEngine

    engine = TinyEngine()
    rows = [json.loads(line) for line in (SPEECH / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]
    output = SPEECH / ("exam_paced.jsonl" if paced else "exam.jsonl")
    with open(output, "w", encoding="utf-8") as log:
        for row in rows:
            samples, rate = soundfile.read(SPEECH.parent / row["file"], dtype="float32")
            assert rate == RATE, row["file"]
            words, broken, live = recognise(engine, samples, paced)
            log.write(json.dumps({"id": row["id"], "reference": row["transcript"], "hypothesis": " ".join(words),
                                  "before_stop": " ".join(live), "settled_changes": broken},
                                 ensure_ascii=False) + "\n")
            log.flush()
    print(f"{len(rows)} clips written to {output}")


def counts(reference, hypothesis):
    """Return [word errors, words, character errors, characters] for one clip."""
    reference, hypothesis = normalise(reference, lenient=True), normalise(hypothesis, lenient=True)
    return [edit_distance(reference.split(), hypothesis.split()), len(reference.split()),
            edit_distance(reference, hypothesis), len(reference)]


def rates(table):
    """Return word and character error rate in percent for a table of `counts` rows."""
    total = np.asarray(table).sum(axis=-2)
    return 100 * total[..., 0] / total[..., 1], 100 * total[..., 2] / total[..., 3]


def with_interval(table):
    """Return 'rate [low to high]' for words and characters."""
    table = np.asarray(table)
    picks = np.random.default_rng(1).integers(0, len(table), (DRAWS, len(table)))
    texts = []
    for rate, drawn in zip(rates(table), rates(table[picks])):
        low, high = np.percentile(drawn, [2.5, 97.5])
        texts.append(f"{rate:5.1f}% [{low:.1f} to {high:.1f}]")
    return texts


def change_with_interval(damaged, clean):
    """Return the rise in word errors in points, with a paired interval over the same clips."""
    damaged, clean = np.asarray(damaged), np.asarray(clean)
    picks = np.random.default_rng(1).integers(0, len(clean), (DRAWS, len(clean)))
    drawn = rates(damaged[picks])[0] - rates(clean[picks])[0]
    low, high = np.percentile(drawn, [2.5, 97.5])
    return f"{rates(damaged)[0] - rates(clean)[0]:+.1f} points [{low:+.1f} to {high:+.1f}]"


def score(path):
    """Print every result that a limit or the report needs."""
    manifest = {row["id"]: row for row in map(json.loads, open(SPEECH / "manifest.jsonl", encoding="utf-8"))}
    results = {row["id"]: row for row in map(json.loads, open(path, encoding="utf-8")) if row["id"] in manifest}
    # The corrected manifest is the truth, even if a transcript was corrected after the run.
    table = {name: counts(manifest[name]["transcript"], row["hypothesis"])
             for name, row in results.items() if manifest[name]["transcript"]}

    def show(label, names):
        words, characters = with_interval([table[name] for name in names])
        print(f"{label:28} {len(names):3} clips  {sum(table[n][1] for n in names):4} words   "
              f"words {words}   characters {characters}")

    real = [name for name in table if manifest[name]["kind"] == "real"]
    clean = [name for name in real if not name.startswith("sada")]
    dialect = [name for name in real if name.startswith("sada")]
    show("FLEURS", [name for name in clean if name.startswith("fleurs")])
    show("Common Voice", [name for name in clean if name.startswith("cv")])
    show("Clean standard Arabic", clean)
    show("Dialect", dialect)
    for variety in ("Najdi", "Hijazi", "Khaliji", "Egyptian"):
        show(f"  {variety}", [name for name in dialect if manifest[name]["variety"] == variety])
    # FLEURS has women only, so genders are compared inside the two sources that have both.
    for source in ("cv", "sada"):
        for gender in ("male", "female"):
            show(f"  {source}, {gender}", [name for name in real if name.startswith(source)
                                            and manifest[name]["gender"] == gender])
    for suffix in ("quiet", "noise15", "noise5"):
        names = [name for name in table if name.endswith("_" + suffix)]
        show(suffix, names)
        base = [table[manifest[name]["derived_from"]] for name in names]
        print(f"{'':28} against the same clean clips: {change_with_interval([table[n] for n in names], base)}")
    for label, names in (("pauses", [name for name in table if name.startswith("pause")]), ("long", ["long"])):
        parts = [table[part] for name in names for part in manifest[name]["derived_from"].split("+")]
        joined, alone = rates([table[name] for name in names])[0], rates(parts)[0]
        print(f"{label:28} words {joined:.1f}%, the same clips alone {alone:.1f}%: {joined - alone:+.1f} points")
    for name, row in manifest.items():
        if not row["transcript"] and name in results:
            print(f"{name:28} words written: {len(results[name]['hypothesis'].split())} {results[name]['hypothesis']}")
    print("settled words that changed:", sum(row["settled_changes"] for row in results.values()))
    print("\nWorst real clips:")
    for name in sorted(real, key=lambda name: -table[name][0] / table[name][1])[:8]:
        print(f"{name} {100 * table[name][0] / table[name][1]:.0f}%\n  said {manifest[name]['transcript']}"
              f"\n  got  {results[name]['hypothesis']}")


def main():
    """Pick the step from the command line."""
    step = sys.argv[1] if len(sys.argv) > 1 else ""
    if step in ("run", "paced"):
        run(step == "paced")
    elif step == "score":
        score(sys.argv[2] if len(sys.argv) > 2 else SPEECH / "exam.jsonl")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
