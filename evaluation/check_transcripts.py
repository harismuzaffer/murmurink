"""Check speech transcripts against an independent recogniser, to find mislabelled clips.

Uses whisper.cpp with large-v3-turbo on real clips only. A high error rate does not prove that a
transcript is wrong (dialect is hard), so flagged clips need a human. Output goes to
testdata/speech/transcript_check.jsonl.
Clips already in that file are skipped, so a stopped run can go on; delete the file to start again.
"""

import json
import subprocess
from pathlib import Path

from text_metrics import score

ROOT = Path(__file__).resolve().parent.parent / "testdata"
WHISPER = next((ROOT / "_downloads/whisper_cpp/bin").rglob("whisper-cli"), None)
MODEL = ROOT / "_downloads/whisper_cpp/ggml-large-v3-turbo-q5_0.bin"
FLAG_ABOVE = 0.35  # lenient character error rate


def transcribe(path):
    """Return the recognised text of one WAV."""
    command = [str(WHISPER), "-m", str(MODEL), "-l", "ar", "-t", "4", "-nt", "-np", "-f", str(path)]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return " ".join(result.stdout.split())


def main():
    """Check every real clip and print error rates per source."""
    if WHISPER is None:
        raise SystemExit("whisper-cli is missing; see docs/TESTING.md")
    manifest = (ROOT / "speech/manifest.jsonl").read_text(encoding="utf-8").splitlines()
    output = ROOT / "speech/transcript_check.jsonl"
    done = {}
    if output.exists():
        done = {row["id"]: row for row in map(json.loads, output.read_text(encoding="utf-8").splitlines())}
    groups = {}
    with open(output, "a", encoding="utf-8") as log:
        for row in map(json.loads, manifest):
            if row["kind"] != "real":
                continue
            known = done.get(row["id"])
            heard = known["hypothesis"] if known else transcribe(ROOT / row["file"])
            pair = (row["transcript"], heard)
            groups.setdefault(row["id"].split("_")[0], []).append(pair)
            if known:
                continue
            error = score([pair], lenient=True)["cer"]
            log.write(json.dumps({"id": row["id"], "cer": round(error, 3), "flagged": error > FLAG_ABOVE,
                                  "reference": row["transcript"], "hypothesis": heard},
                                 ensure_ascii=False) + "\n")
            log.flush()
    for name, pairs in groups.items():
        print(name, "strict", json.dumps(score(pairs)), "lenient", json.dumps(score(pairs, True)))


if __name__ == "__main__":
    main()
