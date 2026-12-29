"""What reaches the server: 16 kHz int16 in 20 ms chunks, whatever rate the browser runs at."""
import json

import numpy as np
import pytest

from browser_tools import wait_for_words

RESAMPLE = """async ([rate, tone]) => {
  const { Resampler } = await import("/static/resampler.js");
  const resampler = new Resampler(rate);
  const output = [];
  for (let start = 0; start < rate; start += 128) {
    const block = Float32Array.from({ length: 128 }, (_, i) => Math.sin(2 * Math.PI * tone * (start + i) / rate));
    output.push(...resampler.process(block));
  }
  return output;
}"""


@pytest.mark.parametrize("rate", [16000, 44100, 48000, 96000, 8000])
def test_resampler(page, rate):
    output = np.array(page.evaluate(RESAMPLE, [rate, 1000]))
    assert abs(len(output) - 16000) < 160
    middle = output[1000:9000]
    assert abs(np.sqrt(np.mean(middle ** 2)) - np.sqrt(0.5)) < 0.01  # as loud as before
    assert np.argmax(np.abs(np.fft.rfft(middle))) * 16000 / len(middle) == pytest.approx(1000, abs=2)
    if rate > 24000:
        # 11 kHz cannot exist at 16 kHz; without a filter it would come back as a 5 kHz tone.
        hidden = np.array(page.evaluate(RESAMPLE, [rate, 11000]))[1000:9000]
        assert np.sqrt(np.mean(hidden ** 2)) < 0.007  # 40 dB down


def test_microphone_audio_on_the_wire(page):
    sent = []

    def on_socket(socket):
        socket.on("framesent", lambda frame: sent.append(frame))

    page.on("websocket", on_socket)
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 5)
    page.get_by_role("button", name="Stop").click()
    page.get_by_role("button", name="Start speaking").wait_for()
    assert json.loads(sent[0]) == {"type": "start", "handwriting": None, "language": "ar", "harakat": False, "fixes": True}
    assert json.loads(sent[-1]) == {"type": "stop"}
    chunks = sent[1:-1]
    assert {len(chunk) for chunk in chunks[:-1]} == {640}
    audio = np.frombuffer(b"".join(chunks), "<i2")
    middle = audio[8000:24000].astype(float)
    print("browser rate:", page.evaluate("new AudioContext().sampleRate"))
    peak = np.argmax(np.abs(np.fft.rfft(middle - middle.mean())))
    assert peak == pytest.approx(440, abs=3)  # the tone set in conftest.py


def test_recorder_is_fetched_while_the_microphone_opens(page):
    """Fetched after it, the first word would be lost on a slow connection."""
    page.evaluate("""() => {
      window.order = [];
      const media = navigator.mediaDevices, real = media.getUserMedia.bind(media);
      const load = AudioWorklet.prototype.addModule;
      AudioWorklet.prototype.addModule = function (file) { order.push("recorder"); return load.call(this, file); };
      media.getUserMedia = async (wish) => { order.push("microphone"); const stream = await real(wish); order.push("open"); return stream; };
    }""")
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 2)
    order = page.evaluate("order")
    assert order.index("recorder") < order.index("open"), order
    page.get_by_role("button", name="Stop").click()
