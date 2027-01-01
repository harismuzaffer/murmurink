#!/bin/sh
# Upload Murmurink to the server and restart it. Saved handwritings in the server's data folder are kept.
set -eu
SERVER=${1:-65.108.51.88}
cd "$(dirname "$0")/.."
ssh "$SERVER" 'mkdir -p khatt/data'
# The model that adds harakat is optional: without it the page does not offer them.
harakat=
if [ -d models/harakat ]; then harakat=models/harakat; fi
# Optional too: without it Murmurink does not notice that somebody goes over to another language.
detector=
if [ -d models/speech/tinylid ]; then detector=models/speech/tinylid; fi
# For the test pages web/browser-test.html and web/engine/learning/test.html, also optional; browser/build.py and
# browser/learning/build.py make them.
browser=
if [ -d models/browser ]; then browser=models/browser; fi
if [ -d models/browser-learning ]; then browser="$browser models/browser-learning"; fi
reader=models/handwriting/htr-small
if [ ! -f $reader/reader.onnx ]; then
    echo "The handwriting reader is missing. Run once: uv run python -m murmurink.handwriting.download" >&2
    exit 1
fi
# Without these only Arabic handwriting can be learned.
english= urdu=
if [ -d models/handwriting/english-reader ]; then english=models/handwriting/english-reader; fi
if [ -d models/handwriting/urdu-reader ]; then urdu=models/handwriting/urdu-reader; fi
# --relative keeps the folders; only what the app needs to run is sent, never local handwritings or test data.
# The reader's original weights stay here: the server reads the converted file. --delete-excluded removes them there.
rsync -az --relative --delete --delete-excluded --exclude __pycache__ --exclude source \
    --include "/$reader/reader.onnx" --include "/$reader/vocab.json" --exclude "/$reader/*" \
    murmurink web models/speech/tinyasr $detector $reader $english $urdu $harakat $browser pyproject.toml uv.lock "$SERVER:khatt/"
rsync -az deploy/Dockerfile deploy/compose.yml deploy/murmurink.caddy "$SERVER:khatt/"
ssh "$SERVER" 'cd khatt && docker compose up -d --build'
