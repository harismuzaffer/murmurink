"""The user runs other programs too: a busy CPU may cost some delay, but it must never add up."""
import multiprocessing
import os
import time

import numpy as np
import pytest

from speech_clips import read_clip

RATE = 16_000
BUSY_SECONDS = (4, 14)  # part of the recording during which the CPU is loaded


def burn():
    while True:
        pass


@pytest.fixture
def burners():
    """One endless loop per CPU thread this program may use, not started yet."""
    processes = [multiprocessing.get_context("spawn").Process(target=burn, daemon=True) for _ in os.sched_getaffinity(0)]
    yield processes
    for process in processes:
        if process.is_alive():
            process.terminate()


def test_delay_stays_bounded_and_recovers(engine, burners):
    audio = np.tile(read_clip("fleurs_15")[0], 2)[:22 * RATE]
    session, began, done, delays, running = engine.open(), time.perf_counter(), 0, [], False
    while done < len(audio):
        now = time.perf_counter() - began
        if not running and now > BUSY_SECONDS[0]:
            running = True
            for process in burners:
                process.start()
        if running and now > BUSY_SECONDS[1] and burners[0].is_alive():
            for process in burners:
                process.terminate()
        # Like the server: everything that arrived during the last call goes into the next one.
        ready = min(len(audio), int(now * RATE))
        if ready > done:
            session.feed(audio[done:ready])
            done = ready
            delays.append((done / RATE, time.perf_counter() - began - done / RATE))
        time.sleep(0.002)
    stopped = time.perf_counter()
    assert session.finish().settled
    finish = time.perf_counter() - stopped

    busy = [delay for at, delay in delays if BUSY_SECONDS[0] + 1 < at < BUSY_SECONDS[1]]
    after = [delay for at, delay in delays if at > BUSY_SECONDS[1] + 3]
    print(f"worst delay busy {max(busy):.2f} s, after {max(after):.2f} s, finish {finish:.2f} s")
    assert max(busy) < 3
    assert np.median(after) < 0.3
    assert finish < 0.7
