"""Added delay: from sending the audio chunk that completes a word to seeing that word on the page.

This measures everything except real recognition; "real ink" also draws with the real method. The stand-in engine shows word n
once it has heard enough loud samples, so the page can work out which chunk brought each word.
"""
import os

import numpy as np
import pytest

from browser_tools import wait_for_words
from murmurink.speech.stand_in import SCRIPT, SECONDS_PER_WORD, SECONDS_TO_CORRECT, VOICE_LEVEL
from test_page import add_handwriting
from test_page_look import choose
from written_pages import learn_real_hand, needs_written_pages

WORDS = 80
LIMIT_MS = 50

RECORD = """(voiceLevel) => {
  window.chunks = []; // {time, voiced}: when each chunk was sent, and loud samples up to and including it
  window.seen = []; // {index, text, time}: when a word was painted
  let voiced = 0;
  const send = WebSocket.prototype.send;
  WebSocket.prototype.send = function (message) {
    if (message instanceof ArrayBuffer) {
      const samples = new Int16Array(message);
      const power = samples.reduce((sum, sample) => sum + (sample / 32768) ** 2, 0) / samples.length;
      if (Math.sqrt(power) >= voiceLevel) voiced += samples.length;
      chunks.push({ time: performance.now(), voiced });
    }
    return send.call(this, message);
  };
  const writing = document.getElementById("writing");
  const texts = new Map();
  new MutationObserver(() => {
    const changed = [];
    [...writing.querySelectorAll(".word")].forEach((word, index) => {
      const text = word.querySelector("img")?.alt ?? word.textContent;
      if (text && texts.get(index) !== text) {
        texts.set(index, text);
        changed.push({ index, text });
      }
    });
    // The first task after an animation frame runs once that frame has been painted.
    requestAnimationFrame(() => setTimeout(() => {
      for (const word of changed) seen.push({ ...word, time: performance.now() });
    }));
  }).observe(writing, { subtree: true, childList: true });
}"""


REAL_INK = [pytest.mark.real_parts, pytest.mark.environment(KHATT_APP="real ink"), needs_written_pages]


@pytest.mark.parametrize("ink, look", [
    ("standard font", {}),
    ("ink", {}),
    ("ink", {"ink": "blue"}),
    ("ink", {"ink": "black"}),
    ("ink", {"background": "dark"}),
    ("ink", {"background": "dark", "ink": "blue"}),
    pytest.param("real ink", {}, marks=REAL_INK),
    pytest.param("real ink", {"ink": "blue"}, marks=REAL_INK),
])
def test_added_delay(page, ink, look):
    if ink == "ink":
        add_handwriting(page)
    if ink == "real ink":
        learn_real_hand(page)
        page.reload()  # as on another day: the handwriting is read from the disk
    choose(page, **look)
    page.evaluate(RECORD, VOICE_LEVEL)
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, WORDS)
    chunks, seen = page.evaluate("[chunks, seen]")
    page.get_by_role("button", name="Stop").click()

    voiced = np.array([chunk["voiced"] for chunk in chunks])
    delays = []
    for word in seen:
        first, corrected = SCRIPT[word["index"] % len(SCRIPT)]
        seconds = (word["index"] + 1) * SECONDS_PER_WORD
        if word["text"] == corrected != first:
            seconds += SECONDS_TO_CORRECT
        chunk = np.searchsorted(voiced, round(seconds * 16000))
        delays.append(word["time"] - chunks[chunk]["time"])
    assert len(delays) >= WORDS and min(delays) > 0
    middle, late = np.percentile(delays, [50, 95])
    print(f"\nadded delay, {ink} {look or ''}: {len(delays)} changes, median {middle:.0f} ms, "
          f"95th percentile {late:.0f} ms, maximum {max(delays):.0f} ms, load average {os.getloadavg()[0]:.1f}")
    assert late < LIMIT_MS
