"""Legibility: can an independent local reader read the writing?

The reader is Nuqta-Arabic-OCR 0.8B (Apache 2.0), a small vision-language model run by llama.cpp on
the CPU. Compare the error rate on generated writing with the rate on real handwriting: the reader
makes mistakes on real pages too, so the number means nothing without that baseline.

Known weakness: a language model may guess a likely word where the picture is unclear. It can
therefore overrate badly drawn common words. docs/TESTING.md reports how strongly it reacts to damage.
"""

import argparse
import base64
import contextlib
import json
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2

from text_metrics import score

DOWNLOADS = Path(__file__).resolve().parent.parent / "testdata/_downloads"
SERVER = DOWNLOADS / "llama_cpp/bin/llama-b13733/llama-server"
MODEL = DOWNLOADS / "recogniser_nuqta/nuqta-ocr-0.8b-Q4_K_M.gguf"
VISION = DOWNLOADS / "recogniser_nuqta/nuqta-ocr-0.8b-mmproj-f16.gguf"
PORT = 8791
THREADS = 4
PROMPT = ("Transcribe the Arabic text in this image exactly as written. "
          "Include only the diacritics (tashkeel) that are visible in the image.")
MAXIMUM_WIDTH = 1600  # the width of the baseline lines; draw generated lines this wide too


@contextlib.contextmanager
def reader():
    """Run the reader on localhost for the length of a `with` block."""
    for path in (SERVER, MODEL, VISION):
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing; see docs/TESTING.md for the download step")
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            # Otherwise we would silently talk to a leftover server with other settings.
            raise RuntimeError(f"Port {PORT} is already in use; stop the old llama-server first")
    command = [str(SERVER), "-m", str(MODEL), "--mmproj", str(VISION), "--host", "127.0.0.1",
               "--port", str(PORT), "-t", str(THREADS), "-tb", str(THREADS), "-c", "8192", "-np", "1",
               "--image-min-tokens", "64", "--image-max-tokens", "4096", "--temp", "0"]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_until_ready(process)
        yield
    finally:
        process.kill()  # it holds no state, and a polite stop waits for the current picture
        process.wait()


def wait_until_ready(process):
    """Block until the model is loaded, or fail if the server stops or takes over two minutes."""
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"llama-server stopped with code {process.returncode}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2):
                return
        except (urllib.error.URLError, OSError):
            time.sleep(0.5)  # still loading
    raise TimeoutError("llama-server did not become ready")


def read_text(image):
    """Return what the reader sees in one BGR picture of a text line. Needs an open `reader()`."""
    if image.shape[1] > MAXIMUM_WIDTH:
        scale = MAXIMUM_WIDTH / image.shape[1]
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    encoded, png = cv2.imencode(".png", image)
    if not encoded:
        raise ValueError("The picture could not be encoded.")
    data = base64.b64encode(png.tobytes()).decode()
    body = {
        "temperature": 0,
        "max_tokens": 200,  # enough for one line; stops a runaway repetition on unreadable pictures
        "messages": [{"role": "user", "content": [
            {"type": "image_url",
             "image_url": {"url": f"data:image/png;base64,{data}"}},
            {"type": "text", "text": PROMPT}]}],
    }
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/v1/chat/completions",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=600) as response:
        return json.load(response)["choices"][0]["message"]["content"]


def main():
    """Read line pictures listed in a JSON-lines file of {"image", "reference"} and print error rates."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("pictures", help="JSON-lines file; image paths are relative to that file")
    parser.add_argument("--output", help="write each reading to this JSON-lines file")
    arguments = parser.parse_args()
    # Turn a kill into a normal exit, so the reader server is stopped too.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
    listing = Path(arguments.pictures)
    rows = [json.loads(line) for line in listing.read_text(encoding="utf-8").splitlines() if line]
    with reader():
        for row in rows:
            image = cv2.imread(str(listing.parent / row["image"]))
            if image is None:
                raise ValueError(f"Not a readable picture: {row['image']}")
            row["hypothesis"] = read_text(image)
    if arguments.output:
        lines = [json.dumps(row, ensure_ascii=False) for row in rows]
        Path(arguments.output).write_text("\n".join(lines) + "\n", encoding="utf-8")
    pairs = [(row["reference"], row["hypothesis"]) for row in rows]
    print(json.dumps({"strict": score(pairs), "lenient": score(pairs, True)}, indent=2))


if __name__ == "__main__":
    main()
