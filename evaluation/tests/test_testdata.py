"""Checks that the built test data matches its manifests. Skipped until the data is built."""

import hashlib
import json

import numpy as np
import pytest
import soundfile

from build_handwriting import OUTPUT as HANDWRITING
from build_handwriting import page_from_lines
from build_speech import OUTPUT as SPEECH
from build_speech import ROOT, add_noise, plausible_rate

pytestmark = pytest.mark.skipif(
    not (SPEECH / "manifest.jsonl").exists() or not (HANDWRITING / "manifest.jsonl").exists(),
    reason="test data not built")


def rows(folder):
    return [json.loads(line) for line in (folder / "manifest.jsonl").read_text(encoding="utf-8").splitlines()]


def test_every_clip_is_16k_mono_and_as_long_as_stated():
    for row in rows(SPEECH):
        info = soundfile.info(ROOT / row["file"])
        assert (info.samplerate, info.channels, info.subtype) == (16000, 1, "PCM_16")
        assert info.duration == pytest.approx(row["seconds"], abs=0.02)


def test_speech_covers_what_was_asked():
    clips = rows(SPEECH)
    real = [row for row in clips if row["kind"] == "real"]
    assert len(real) >= 55
    assert {row["gender"] for row in real} == {"male", "female"}
    assert max(row["seconds"] for row in clips) > 180
    assert all(row["transcript"].strip() for row in real)
    assert all(row["source"] and row["licence"] for row in clips)
    assert {row["id"] for row in clips if row["transcript"] == ""} == {"silence", "noise_white", "noise_brown"}


def test_handwriting_splits_do_not_share_pages():
    pages = [row for row in rows(HANDWRITING) if row["split"] != "bad"]
    items = {}
    for row in pages:
        digest = hashlib.sha256((ROOT / row["file"]).read_bytes()).hexdigest()
        assert digest not in items, f"{row['id']} repeats {items.get(digest)}"
        items[digest] = row["id"]
        assert row["transcript"].strip() and row["source"] and row["licence"]
    writers = {row["writer"] for row in pages}
    assert len(writers) >= 5
    for writer in writers:
        assert {row["split"] for row in pages if row["writer"] == writer} == {"source", "heldout"}


def test_bad_inputs_state_what_should_happen():
    assert all(row["expected"] for row in rows(HANDWRITING) if row["split"] == "bad")


def test_noise_is_mixed_at_the_requested_level():
    generator = np.random.default_rng(0)
    speech, noise = generator.normal(0, 0.1, 16000), generator.normal(0, 0.3, 4000)
    added = add_noise(speech, noise, 5) - speech
    assert 10 * np.log10(np.mean(speech ** 2) / np.mean(added ** 2)) == pytest.approx(5, abs=0.01)


def test_truncated_clip_is_rejected():
    assert not plausible_rate("ا" * 200, 2.3)
    assert plausible_rate("ا" * 100, 10)


def test_lines_are_right_aligned():
    page = page_from_lines([np.zeros((10, 50, 3), np.uint8), np.zeros((10, 20, 3), np.uint8)])
    assert page[95, 129].sum() == 0 and page[95, 109].sum() == 765
