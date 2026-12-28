"""Load the test clips: FLEURS ar_eg test, Common Voice 17 Arabic test, Casablanca Egypt."""
import csv
import io
import json
import random
import tarfile
from pathlib import Path

import numpy as np
import soundfile as sf

MODELS = Path("/home/tux/code/me/khatt/models/speech")
RATE = 16000


def _read(blob: bytes) -> np.ndarray:
    audio, rate = sf.read(io.BytesIO(blob), dtype="float32", always_2d=True)
    audio = audio.mean(axis=1)
    if rate != RATE:
        # Linear interpolation is enough for 48k/44.1k speech after a box low-pass.
        width = max(1, round(rate / RATE))
        audio = np.convolve(audio, np.ones(width) / width, mode="same")
        positions = np.arange(int(len(audio) * RATE / rate)) * rate / RATE
        audio = np.interp(positions, np.arange(len(audio)), audio)
    return audio.astype(np.float32)


def fleurs(count: int, seed: int = 7, split: str = "test") -> list[tuple[str, np.ndarray, str]]:
    """Return `count` random (id, audio, reference) clips; one clip per sentence."""
    with open(MODELS / f"_dl/{split}.tsv", encoding="utf-8") as handle:
        rows = [r for r in csv.reader(handle, delimiter="\t", quoting=csv.QUOTE_NONE)]
    by_sentence = {}
    for row in rows:
        by_sentence.setdefault(row[0], row)
    chosen = random.Random(seed).sample(sorted(by_sentence.values()), min(count, len(by_sentence)))
    wanted = {row[1]: row[2] for row in chosen}
    clips = []
    with tarfile.open(MODELS / f"_dl/{split}.tar.gz") as archive:
        for member in archive:
            name = Path(member.name).name
            if name in wanted:
                clips.append((name, _read(archive.extractfile(member).read()), wanted[name]))
    return sorted(clips, key=lambda clip: clip[0])


def parquet(path: Path, text_column: str, count: int, seed: int = 7):
    """Return `count` random clips from a Hugging Face audio parquet file."""
    import pyarrow.parquet as pq

    table = pq.read_table(path, columns=["audio", text_column])
    picks = sorted(random.Random(seed).sample(range(len(table)), min(count, len(table))))
    rows = table.take(picks).to_pylist()
    return [(str(i), _read(r["audio"]["bytes"]), r[text_column]) for i, r in zip(picks, rows)]


def clartts(count: int, seed: int = 7):
    """Classical Arabic audiobook test clips; a check on speech unlike FLEURS and Common Voice."""
    import pyarrow.parquet as pq

    rows = pq.read_table(MODELS / "_clartts/test.parquet").to_pylist()
    clips = []
    for index in sorted(random.Random(seed).sample(range(len(rows)), min(count, len(rows)))):
        row, buffer = rows[index], io.BytesIO()
        sf.write(buffer, np.array(row["audio"], np.float32), int(row["sampling_rate"]), format="WAV", subtype="FLOAT")
        clips.append((str(index), _read(buffer.getvalue()), row["text"]))
    return clips


def project_clips(source: str):
    """Real clips from the project's own test set (ticket R3) whose source link contains `source`."""
    root = Path("/home/tux/code/me/khatt/testdata")
    items = [json.loads(line) for line in open(root / "speech/manifest.jsonl", encoding="utf-8")]
    return [(i["id"], _read((root / i["file"]).read_bytes()), i["transcript"])
            for i in items if i["kind"] == "real" and source in i["source"]]


def without_pauses(audio: np.ndarray) -> np.ndarray:
    """Drop every quiet stretch beyond 120 ms, so speech never stops."""
    frames = audio[:len(audio) // 480 * 480].reshape(-1, 480)
    level = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-12)
    quiet = level < np.percentile(level, 95) - 25
    keep, run = [], 0
    for index, is_quiet in enumerate(quiet):
        run = run + 1 if is_quiet else 0
        if run <= 4:
            keep.append(index)
    return frames[keep].reshape(-1)


def long_dev(seconds: int):
    """One long recording: FLEURS dev clips with their natural pauses."""
    parts, texts = [], []
    for _, audio, text in fleurs(100, seed=5, split="dev"):
        if sum(map(len, parts)) < seconds * RATE:
            parts.append(audio * 0.05 / (np.sqrt((audio ** 2).mean()) + 1e-9))
            texts.append(text)
    return [("long", np.concatenate(parts).astype(np.float32), " ".join(texts))]


def nopause(count: int, split: str = "test"):
    """Return `count` clips of about 60 s of continuous speech, joined from FLEURS."""
    source = iter(fleurs(200, seed=11, split=split))
    clips = []
    for number in range(count):
        parts, texts = [], []
        while sum(map(len, parts)) < 60 * RATE:
            _, audio, text = next(source)
            # Bring recordings to one level so the pause threshold means the same thing.
            parts.append(without_pauses(audio * 0.05 / (np.sqrt((audio ** 2).mean()) + 1e-9)))
            texts.append(text)
        clips.append((f"nopause{number}", np.concatenate(parts).astype(np.float32), " ".join(texts)))
    return clips


def load(name: str, count: int):
    """Load a named test set."""
    if name == "clartts":
        return clartts(count)
    if name == "sada":
        return project_clips("SADA22")[:count]
    # The dev sets are for tuning the app; nothing in testdata/ comes from that split.
    if name == "dev":
        return fleurs(count, seed=3, split="dev")
    if name == "devnopause":
        return nopause(count, split="dev")
    if name == "devlong":
        return long_dev(count)
    if name == "nopause":
        return nopause(count)
    if name == "fleurs":
        return fleurs(count)
    if name == "cv":
        return parquet(MODELS / "_cv/ar/test-00000-of-00008.parquet", "sentence", count)
    if name == "egypt":
        return parquet(MODELS / "_casablanca/Egypt/test-00000-of-00002.parquet", "transcription", count)
    raise ValueError(f"unknown test set: {name}")
