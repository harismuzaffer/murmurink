"""Build testdata/speech: real Arabic clips with transcripts, plus derived stress cases.

Sources (test splits only):
  FLEURS ar_eg       CC BY 4.0        read Modern Standard Arabic; all test speakers are labelled female
  Common Voice 17 ar CC0 1.0          crowd recordings on ordinary microphones, one clip per speaker
  SADA 2022          CC BY-NC-SA 4.0  Saudi TV, mostly dialect; no speaker identity is published

The choice is seeded, so running this again selects the same clips.
Every WAV is 16 kHz, mono, 16-bit.
"""

import csv
import json
import random
import subprocess
import tarfile
from pathlib import Path

import fsspec
import numpy as np
import pyarrow.parquet as parquet
import soundfile

ROOT = Path(__file__).resolve().parent.parent / "testdata"
DOWNLOADS = ROOT / "_downloads"
OUTPUT = ROOT / "speech"
RATE = 16000
SEED = 20261227

FLEURS_URL = "https://huggingface.co/datasets/google/fleurs"
COMMON_VOICE_URL = "https://huggingface.co/datasets/fixie-ai/common_voice_17_0"
SADA_URL = "https://huggingface.co/datasets/MohamedRashad/SADA22"
COMMON_VOICE_FILE = COMMON_VOICE_URL + "/resolve/main/ar/test-00000-of-00008.parquet"
SADA_FILE = SADA_URL + "/resolve/main/data/test-00000-of-00001.parquet"

FLEURS_COUNT = 18
COMMON_VOICE_PER_GENDER = 11
SADA_PER_GROUP = 3
SADA_DIALECTS = ("Najdi", "Hijazi", "Khaliji", "Egyptian")
SADA_ROW_GROUPS = 12  # each is about 20 MB; a slice keeps the download small


def decode(audio_bytes):
    """Decode any audio format to 16 kHz mono float samples with ffmpeg."""
    command = ["ffmpeg", "-v", "error", "-threads", "1", "-i", "pipe:0",
               "-ac", "1", "-ar", str(RATE), "-f", "s16le", "pipe:1"]
    result = subprocess.run(command, input=audio_bytes, capture_output=True, check=True)
    return np.frombuffer(result.stdout, dtype=np.int16).astype(np.float32) / 32768


def save(folder, name, samples, entry):
    """Write one WAV and return its manifest row."""
    path = OUTPUT / folder / f"{name}.wav"
    path.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(path, np.clip(samples, -1, 1), RATE, subtype="PCM_16")
    return {"id": name, "file": str(path.relative_to(ROOT)), "seconds": round(len(samples) / RATE, 2), **entry}


def plausible_rate(text, seconds):
    """Reject clips whose audio is cut short or whose transcript is wrong.

    Natural Arabic runs at roughly 5 to 20 written characters per second. FLEURS has a few
    clips far outside that, such as a 2-second file with a two-sentence transcript.
    """
    return 5 <= len(text) / seconds <= 20


def fleurs_clips(rng):
    """Pick clips of different sentences, spread evenly over the length range."""
    with open(DOWNLOADS / "fleurs/test.tsv", encoding="utf-8") as file:
        rows = list(csv.reader(file, delimiter="\t", quoting=csv.QUOTE_NONE))
    rows = [row for row in rows if plausible_rate(row[3], int(row[5]) / RATE)]
    rng.shuffle(rows)
    one_per_sentence = sorted({row[0]: row for row in rows}.values(), key=lambda row: int(row[5]))
    positions = np.linspace(0, len(one_per_sentence) - 1, FLEURS_COUNT).astype(int)
    entries = []
    with tarfile.open(DOWNLOADS / "fleurs/test.tar.gz") as archive:
        members = {Path(member.name).name: member for member in archive if member.isfile()}
        for number, position in enumerate(positions, start=1):
            row = one_per_sentence[position]
            samples = decode(archive.extractfile(members[row[1]]).read())
            entries.append(save("clean", f"fleurs_{number:02}", samples, {
                "transcript": row[2], "kind": "real", "variety": "MSA", "gender": row[6].lower(),
                "speaker": None, "source": FLEURS_URL, "source_item": row[1], "licence": "CC-BY-4.0"}))
    return entries


def common_voice_clips(rng):
    """Pick validated clips, one per speaker, balanced by gender."""
    with fsspec.open(COMMON_VOICE_FILE) as remote:
        rows = parquet.ParquetFile(remote).read(
            columns=["client_id", "path", "audio", "sentence", "up_votes", "down_votes", "gender", "accent"]
        ).to_pylist()
    rng.shuffle(rows)
    entries, speakers = [], set()
    for gender in ("male", "female"):
        chosen = 0
        for row in rows:
            validated = row["up_votes"] >= 2 and row["down_votes"] == 0
            if chosen == COMMON_VOICE_PER_GENDER:
                break
            if not validated or not row["gender"].startswith(gender) or row["client_id"] in speakers:
                continue
            if len(row["sentence"].split()) < 3:
                continue
            speakers.add(row["client_id"])
            chosen += 1
            entries.append(save("clean", f"cv_{gender}_{chosen:02}", decode(row["audio"]["bytes"]), {
                "transcript": row["sentence"], "kind": "real",
                "variety": row["accent"] or "not stated (read text)",
                "gender": gender, "speaker": row["client_id"][:16], "source": COMMON_VOICE_URL,
                "source_item": Path(row["path"]).name, "licence": "CC0-1.0"}))
    return entries


def sada_clips(rng):
    """Pick dialect clips of 3 to 20 seconds, balanced by dialect and gender where possible."""
    entries = []
    counts = {}
    with fsspec.open(SADA_FILE) as remote:
        table = parquet.ParquetFile(remote)
        groups = sorted(rng.sample(range(table.num_row_groups), SADA_ROW_GROUPS))
        for group in groups:
            rows = table.read_row_group(group).to_pylist()
            rng.shuffle(rows)
            taken_here = {}
            for row in rows:
                key = (row["speaker_dialect"], row["speaker_gender"])
                if key[0] not in SADA_DIALECTS or key[1] not in ("Male", "Female"):
                    continue
                # One per group and category, so clips come from different parts of the corpus.
                if counts.get(key, 0) == SADA_PER_GROUP or taken_here.get(key):
                    continue
                if len(row["text"].split()) < 5:
                    continue
                samples = decode(row["audio"]["bytes"])
                if not 3 <= len(samples) / RATE <= 20:
                    continue
                taken_here[key] = True
                counts[key] = counts.get(key, 0) + 1
                name = f"sada_{key[0].lower()}_{key[1].lower()}_{counts[key]}"
                entries.append(save("clean", name, samples, {
                    "transcript": row["text"], "kind": "real", "variety": key[0], "gender": key[1].lower(),
                    "speaker": None, "source": SADA_URL, "source_item": f"test row group {group}",
                    "licence": "CC-BY-NC-SA-4.0"}))
    return entries


def add_noise(samples, noise, snr_db):
    """Mix noise into speech at the given signal-to-noise ratio."""
    noise = np.resize(noise, len(samples))
    speech_power = np.mean(samples ** 2)
    noise_power = np.mean(noise ** 2)
    return samples + noise * np.sqrt(speech_power / noise_power / 10 ** (snr_db / 10))


def babble(clips, length):
    """Overlay several other speakers, which is harder and more realistic than hiss."""
    mixture = np.zeros(length, dtype=np.float32)
    for clip in clips:
        mixture += np.resize(clip, length) / (np.sqrt(np.mean(clip ** 2)) + 1e-9)
    return mixture


def load(entry):
    """Read the samples of a manifest row."""
    return soundfile.read(ROOT / entry["file"], dtype="float32")[0]


def derived_clips(real, rng):
    """Make the stress cases from the real clips."""
    generator = np.random.default_rng(SEED)
    fleurs = [entry for entry in real if entry["id"].startswith("fleurs")]
    common_voice = [entry for entry in real if entry["id"].startswith("cv")]
    bases = rng.sample(fleurs, 4) + rng.sample(common_voice, 4)
    others = [load(entry) for entry in real if entry not in bases]
    entries = []

    def derive(base, name, samples, change):
        copied = {key: base[key] for key in
                  ("transcript", "variety", "gender", "speaker", "source", "source_item", "licence")}
        entries.append(save("derived", name, samples,
                            {**copied, "kind": "derived", "derived_from": base["id"], "change": change}))

    for base in bases:
        samples = load(base)
        noise = babble(rng.sample(others, 4), len(samples))
        derive(base, f"{base['id']}_noise15", add_noise(samples, noise, 15), "babble noise, 15 dB SNR")
        derive(base, f"{base['id']}_noise5", add_noise(samples, noise, 5), "babble noise, 5 dB SNR")
        quiet = samples * (0.01 / max(np.abs(samples).max(), 1e-9))
        derive(base, f"{base['id']}_quiet", quiet, "peak lowered to -40 dBFS")

    room = lambda seconds: generator.normal(0, 0.0005, int(seconds * RATE)).astype(np.float32)
    for number in range(4):
        first, second = fleurs[2 * number], fleurs[2 * number + 1]
        samples = np.concatenate([room(2), load(first), room(6), load(second), room(4)])
        joined = {**first, "id": f"{first['id']}+{second['id']}",
                  "source_item": f"{first['source_item']}, {second['source_item']}",
                  "transcript": f"{first['transcript']} {second['transcript']}"}
        derive(joined, f"pause_{number + 1}", samples, "2 s lead-in, 6 s pause between sentences, 4 s tail")

    parts, texts, used = [], [], []
    for entry in fleurs:
        parts += [load(entry), room(0.7)]
        texts.append(entry["transcript"])
        used.append(entry)
    joined = {**fleurs[0], "id": "+".join(entry["id"] for entry in used), "source_item": "several",
              "transcript": " ".join(texts)}
    derive(joined, "long", np.concatenate(parts), "all FLEURS clips joined with 0.7 s gaps")

    empty = {"transcript": "", "kind": "synthetic", "variety": None, "gender": None, "speaker": None,
             "source": "generated by build_speech.py", "source_item": None, "licence": "none needed"}
    silence = np.zeros(15 * RATE, dtype=np.float32)
    white = generator.normal(0, 0.05, 15 * RATE).astype(np.float32)
    # Brown noise resembles a fan or road rumble; subtracting the mean stops it drifting off scale.
    brown = np.cumsum(white)
    brown = 0.2 * (brown - brown.mean()) / np.abs(brown - brown.mean()).max()
    entries.append(save("derived", "silence", silence, {**empty, "change": "digital silence"}))
    entries.append(save("derived", "noise_white", white, {**empty, "change": "white noise"}))
    entries.append(save("derived", "noise_brown", brown, {**empty, "change": "brown noise"}))
    return entries


def main():
    """Build all clips and write testdata/speech/manifest.jsonl."""
    rng = random.Random(SEED)
    real = fleurs_clips(rng) + common_voice_clips(rng) + sada_clips(rng)
    entries = real + derived_clips(real, rng)
    with open(OUTPUT / "manifest.jsonl", "w", encoding="utf-8") as file:
        for entry in entries:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"{len(real)} real clips, {len(entries) - len(real)} derived or synthetic clips")


if __name__ == "__main__":
    main()
