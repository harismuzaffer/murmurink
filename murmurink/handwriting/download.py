"""Install the handwriting readers, once: `uv run python -m murmurink.handwriting.download`.

Downloads the weights and converts those that are not yet in ONNX, the form that the app reads.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

from murmurink.handwriting.english import download as english
from murmurink.handwriting.installed import FOLDERS
from murmurink.handwriting.reader import MODEL_FILE, MODEL_FOLDER

SOURCE = "https://huggingface.co/rakansuliman/arabic-htr-small/resolve/main/"
# The files that were tested. A changed file is refused.
FILES = {
    "vocab.json": "13e8f28095ad6b39143786ee325ef076defa5452490808c5931280a89c4647c8",
    "model.safetensors": "3c760b7611bc42510275c3e408a0f7eeeea67355f3e75c49ec35c7111a6bd575",
}
URDU_SOURCE = "https://huggingface.co/loay/pg-ocr-urdu-v1/resolve/main/"
URDU_FILES = {  # name there: name here, checksum
    "vocab.json": ("vocab.json", "1f159c0eec1bee93ce2569012ae0e8b993937a7ed5a9f02a9a5eef2c949be97f"),
    "model_fp16.onnx": (MODEL_FILE, "6b75dc3948891390657f2bddd329d7f3a902c16d53186b8415967bdafeafaf80"),
}


def main() -> None:
    """Fetch what is missing, check every file, and convert the weights."""
    for name, wanted in FILES.items():
        fetch(SOURCE + name, MODEL_FOLDER / name, wanted)
    if not (MODEL_FOLDER / MODEL_FILE).exists():
        convert_weights()
    for name, (own_name, wanted) in URDU_FILES.items():
        fetch(URDU_SOURCE + name, FOLDERS["ur"] / own_name, wanted)
    english.install(fetch)
    print(f"The handwriting readers for Arabic, English and Urdu are ready in {MODEL_FOLDER.parent}")


def fetch(address: str, path: Path, wanted: str) -> None:
    """Download a file if it is missing, and check it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        print(f"Downloading {address.rsplit('/', 1)[-1]}")
        partial = path.with_suffix(".part")
        urllib.request.urlretrieve(address, partial)
        check(partial, wanted)
        partial.rename(path)
    check(path, wanted)


def convert_weights() -> None:
    # Imported here, because torch is large and only this step needs it.
    try:
        from murmurink.handwriting.convert import convert
    except ModuleNotFoundError as missing:
        sys.exit(f"{missing.name} is not installed. Run `uv sync` first; it is part of the development packages.")
    print("Converting the weights")
    partial = MODEL_FOLDER / f"{MODEL_FILE}.part"  # renamed when it is whole and checked
    convert(MODEL_FOLDER, partial)
    partial.rename(MODEL_FOLDER / MODEL_FILE)


def check(path: Path, wanted: str) -> None:
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != wanted:
            sys.exit(f"{path} is not the file that was tested. Delete it and try again.")


if __name__ == "__main__":
    main()
