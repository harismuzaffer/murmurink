"""Latency summary from a JSON-lines log of timestamped events.

Each line is {"id": "<utterance or update id>", "event": "<name>", "time_ms": <number>}.
All times must come from one monotonic clock. The measured spans are:

  first_partial: word_spoken  -> partial_shown   (target: under 500 ms)
  final:         speech_ended -> final_shown     (target: under 700 ms)
  render:        render_start -> render_end      (target: under 50 ms)

`word_spoken` is the moment the first word ENDS in the audio, not when recording starts.
The first `partial_shown` counts; later partials for the same id are ignored.
"""

import argparse
import json
import sys

import numpy as np

SPANS = {
    "first_partial": ("word_spoken", "partial_shown", 500),
    "final": ("speech_ended", "final_shown", 700),
    "render": ("render_start", "render_end", 50),
}


def first_times(events):
    """Map (id, event name) to the earliest time it was logged."""
    times = {}
    for event in events:
        key = (event["id"], event["event"])
        times[key] = min(event["time_ms"], times.get(key, float("inf")))
    return times


def summarise(events):
    """Return count, missing count, median, p95 and maximum for every span in the log."""
    times = first_times(events)
    summary = {}
    for name, (start, end, target) in SPANS.items():
        started = [item for item, event in times if event == start]
        if not started:
            continue
        durations = [times[item, end] - times[item, start] for item in started if (item, end) in times]
        if any(duration < 0 for duration in durations):
            raise ValueError(f"{name}: an end event is earlier than its start event; check the clock")
        summary[name] = {
            "count": len(durations),
            # A result that never appeared is a failure, so it must stay visible.
            "missing": len(started) - len(durations),
            "median_ms": float(np.median(durations)) if durations else None,
            "p95_ms": float(np.percentile(durations, 95)) if durations else None,
            "max_ms": max(durations) if durations else None,
            "target_ms": target,
        }
    return summary


def main():
    """Print the latency summary of an event log."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("log", help="JSON-lines event log")
    arguments = parser.parse_args()
    with open(arguments.log, encoding="utf-8") as file:
        events = [json.loads(line) for line in file if line.strip()]
    summary = summarise(events)
    if not summary:
        sys.exit("The log holds no known start events.")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
