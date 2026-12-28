"""Tests for the latency summary."""

import pytest

from latency import summarise


def event(item, name, time):
    return {"id": item, "event": name, "time_ms": time}


def test_median_and_p95():
    events = []
    for number in range(1, 101):
        events += [event(str(number), "speech_ended", 1000), event(str(number), "final_shown", 1000 + number)]
    final = summarise(events)["final"]
    assert final["median_ms"] == pytest.approx(50.5)
    assert final["p95_ms"] == pytest.approx(95.05)
    assert final["count"] == 100


def test_only_first_partial_counts():
    events = [event("a", "word_spoken", 0), event("a", "partial_shown", 900), event("a", "partial_shown", 300)]
    assert summarise(events)["first_partial"]["median_ms"] == 300


def test_missing_result_is_reported():
    final = summarise([event("a", "speech_ended", 0)])["final"]
    assert final["missing"] == 1
    assert final["median_ms"] is None


def test_negative_span_is_rejected():
    with pytest.raises(ValueError, match="clock"):
        summarise([event("a", "render_start", 10), event("a", "render_end", 5)])
