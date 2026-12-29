"""The real speech engine in Firefox: from a word being spoken to the word being visible.

A recording is played into the page through the audio graph, in place of the microphone, because
Firefox's fake microphone can only play a tone. Not covered: the delay of a real microphone.
Clips and word end times (found by Whisper) are described in clips/README.md.
"""
import json
import os
import wave
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pytest

from test_page import SHOTS, WATCH_SETTLED, shoot
from written_pages import learn_real_hand, needs_written_pages

CLIPS = Path(__file__).parent / "clips"
TARGET_MS = 550  # the worst acceptable 95th percentile; 50 more than the goal since other languages are noticed (docs/BOARD.md)
FOLD = str.maketrans("أإآٱىة", "اااايه", "ًٌٍَُِّْـ.،؟!؛:…\"'«»,?;")

# Replaces the microphone by the recording. `spokenAt` is the page time at which it starts to play.
PLAY = """() => {
  navigator.mediaDevices.getUserMedia = async () => {
    const context = new AudioContext();
    const data = await (await fetch("/clip.wav")).arrayBuffer();
    const source = new AudioBufferSourceNode(context, { buffer: await context.decodeAudioData(data) });
    const microphone = context.createMediaStreamDestination();
    source.connect(microphone);
    const starts = context.currentTime + 0.5;
    source.start(starts);
    window.spokenAt = performance.now() + (starts - context.currentTime) * 1000;
    source.onended = () => { window.clipEnded = true; };
    return microphone.stream;
  };
}"""

# Records the visible words after every change, once they have been painted.
RECORD = """() => {
  window.states = [];
  const writing = document.getElementById("writing");
  const send = WebSocket.prototype.send;
  window.chunkTimes = [];
  window.firstChunks = [];
  WebSocket.prototype.send = function (message) {
    if (message instanceof ArrayBuffer) {
      chunkTimes.push(performance.now());
      if (firstChunks.length < 400) firstChunks.push([...new Int16Array(message)]);
    }
    return send.call(this, message);
  };
  let last = "";
  new MutationObserver(() => {
    const words = [...writing.querySelectorAll(".word")].map((word) =>
      word.querySelector("img")?.alt ?? word.textContent).filter(Boolean);
    if (words.join(" ") === last) return;
    last = words.join(" ");
    const places = [...writing.querySelectorAll(".word")].map((word) => [word.offsetLeft, word.offsetTop]);
    requestAnimationFrame(() => setTimeout(() => states.push({ time: performance.now(), words, places })));
  }).observe(writing, { subtree: true, childList: true });
}"""


def fold(word):
    """The word without marks and spelling variants, as in the word times."""
    return word.translate(FOLD)


def word_delays(states, spoken, spoken_at):
    """Milliseconds from the end of each spoken word to its first correct appearance."""
    texts = [[fold(word) for word in state["words"]] for state in states]
    delays = []
    matches = SequenceMatcher(None, texts[-1], [word for word, _ in spoken], autojunk=False)
    for shown_from, spoken_from, size in matches.get_matching_blocks():
        for i in range(size):
            index, (word, end) = shown_from + i, spoken[spoken_from + i]
            # A word may move by one place when an earlier one is split or merged.
            first = next(state["time"] for state, text in zip(states, texts)
                         if word in text[max(0, index - 1):index + 2])
            delays.append(first - spoken_at - end * 1000)
    return delays


def capture_delay(chunks, sent, clip, spoken_at):
    """Milliseconds from the last sound in a chunk being played to its sending, found by matching the audio."""
    heard = np.concatenate(chunks).astype(float)
    played = clip[:len(heard) // 2].astype(float)
    size = len(heard) + len(played)
    match = np.fft.irfft(np.fft.rfft(heard, size) * np.conj(np.fft.rfft(played, size)), size)
    offset = int(np.argmax(match[:len(heard)]))  # where the clip starts in the audio that was sent
    ends = np.cumsum([len(chunk) for chunk in chunks])
    delays = [time - spoken_at - (end - offset) / 16 for time, end in zip(sent, ends) if end > offset]
    return float(np.median(delays))


def changes(states):
    """Count words that were on the page and were then replaced or removed, and lines that jumped."""
    replaced = moved = 0
    for before, after in zip(states, states[1:]):
        matches = SequenceMatcher(None, before["words"], after["words"], autojunk=False).get_matching_blocks()
        replaced += len(before["words"]) - sum(size for _, _, size in matches)
        moved += sum(before["places"][a + i][1] != after["places"][b + i][1]
                     for a, b, size in matches for i in range(size))
    return replaced, moved


@pytest.mark.real_parts
@pytest.mark.parametrize("clip, ink", [
    pytest.param("continuous", True, marks=needs_written_pages),
    pytest.param("natural", True, marks=needs_written_pages),
    ("natural", False),
])
def test_spoken_words_become_visible(page, clip, ink):
    page.route("**/clip.wav", lambda route: route.fulfill(path=CLIPS / f"{clip}.wav", content_type="audio/wav"))
    spoken = json.loads((CLIPS / f"{clip}.json").read_text())["words"]
    with wave.open(str(CLIPS / f"{clip}.wav")) as recording:
        seconds = recording.getnframes() / recording.getframerate()
        audio = np.frombuffer(recording.readframes(recording.getnframes()), "<i2")
    if ink:
        learn_real_hand(page)
        page.reload()  # as on another day: the handwriting is read from the disk
    page.evaluate(PLAY)
    page.evaluate(RECORD)
    page.evaluate(WATCH_SETTLED)
    page.get_by_role("button", name="Start speaking").click()
    page.wait_for_timeout(seconds * 500)
    shoot(page, f"real_{clip}_live")
    while not page.evaluate("window.clipEnded === true"):
        page.wait_for_timeout(100)
    live = page.evaluate("states.length")
    pressed = page.evaluate("performance.now()")
    page.get_by_role("button", name="Stop").click()
    page.get_by_role("button", name="Start speaking").wait_for(timeout=15000)
    finished = page.evaluate("performance.now()")
    page.wait_for_timeout(300)
    shoot(page, f"real_{clip}_final")

    states, spoken_at, sent = page.evaluate("[states, spokenAt, chunkTimes]")
    capture = capture_delay(page.evaluate("firstChunks"), sent, audio, spoken_at)
    # Kept beside the screenshots, to look into slow or restless words afterwards.
    record = {"states": states[:live], "final": states[-1]["words"], "spoken_at": spoken_at}
    (SHOTS / f"real_{clip}.json").write_text(json.dumps(record, ensure_ascii=False))
    delays = word_delays(states, spoken, spoken_at)
    replaced, moved = changes(states[:live])
    middle, late = np.percentile(delays, [50, 95])
    gaps = np.diff(sent)
    print(f"\n{clip}, {'ink' if ink else 'standard font'}: {len(delays)} of {len(spoken)} spoken words matched; "
          f"delay median {middle:.0f} ms, 95th percentile {late:.0f} ms, maximum {max(delays):.0f} ms\n"
          f"  of which {capture:.0f} ms from the last sound in a chunk to sending it\n"
          f"  load average {os.getloadavg()[0]:.1f}; final text {finished - pressed:.0f} ms after Stop; per 100 words shown: "
          f"{100 * replaced / len(states[-1]['words']):.0f} replaced, {100 * moved / len(states[-1]['words']):.0f} "
          f"moved to another line; longest gap between audio chunks {max(gaps):.0f} ms")
    assert page.evaluate("problems") == []  # settled words neither redrawn nor moved
    assert len(delays) > 0.78 * len(spoken)  # the clips' word lists have mistakes of their own
    assert late < TARGET_MS
