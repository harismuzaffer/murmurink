"""Smallest working live example. Usage: live_example.py FILE.wav (16 kHz mono).

Plays the file at real speed and prints the text whenever it changes.
"""
import os
import sys
import time

import soundfile

# Read by the patched TinyASR build (third_party/tinyasr-knobs.patch).
os.environ.update(KHATT_REFRESH_MS="120", KHATT_GAP="0.5", KHATT_LIVE_BEAM="1", KHATT_CAP_S="5", KHATT_CTX_S="2")

from hold import Hold
from tinyasr_engine import TinyLive

audio, rate = soundfile.read(sys.argv[1], dtype="float32")
if rate != 16000 or audio.ndim != 1:
    sys.exit("need 16 kHz mono audio")

recogniser, hold, shown = TinyLive(threads=4), Hold(seconds=0.14), []
recogniser.start()
began = time.perf_counter()
for start in range(0, len(audio), 320):  # 20 ms, as a microphone would deliver
    time.sleep(max(0, began + (start + 320) / rate - time.perf_counter()))
    words = recogniser.feed(audio[start:start + 320]).split()
    visible = hold.update(time.perf_counter(), words)  # call on every chunk, even without new text
    if visible != shown:
        shown = visible
        print(f"{time.perf_counter() - began:5.2f}s ", " ".join(shown))
print("final: ", recogniser.finish())
