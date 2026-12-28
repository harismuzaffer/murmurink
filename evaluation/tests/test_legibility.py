"""Tests for the legibility calibration without starting the reader model."""

import json

import numpy as np
import pytest

import calibrate_legibility as calibration
import legibility


def test_condition_logs_every_reading(monkeypatch, tmp_path):
    monkeypatch.setattr(calibration, "READINGS", tmp_path)
    monkeypatch.setattr(calibration, "picture", lambda *_: np.full((60, 400, 3), 255, np.uint8))
    monkeypatch.setattr(calibration, "read_text", lambda _: "نص")
    pairs = calibration.run_condition("printed")
    rows = [json.loads(line) for line in (tmp_path / "printed.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(pairs) == len(rows) == 16
    assert rows[0]["hypothesis"] == "نص"


def test_remove_dots_keeps_letters():
    page = np.full((100, 300, 3), 255, np.uint8)
    page[40:80, 20:60] = page[40:80, 100:140] = page[40:80, 200:240] = 0
    page[20:26, 40:46] = 0  # the dot
    cleaned = calibration.remove_dots(page)
    assert cleaned[23, 43].min() == 255
    assert cleaned[60, 40].max() == 0


def test_missing_model_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(legibility, "MODEL", tmp_path / "absent.gguf")
    with pytest.raises(FileNotFoundError, match="absent.gguf"):
        with legibility.reader():
            pass
