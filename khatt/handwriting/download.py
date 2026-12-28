"""Download the handwriting reader's weights, once: `uv run python -m khatt.handwriting.download`."""
import hashlib
import sys
import urllib.request

from khatt.handwriting.reader import MODEL_FOLDER

SOURCE = "https://huggingface.co/rakansuliman/arabic-htr-small/resolve/main/"
# The files that were tested. A changed file is refused.
FILES = {
    "vocab.json": "13e8f28095ad6b39143786ee325ef076defa5452490808c5931280a89c4647c8",
    "model.safetensors": "3c760b7611bc42510275c3e408a0f7eeeea67355f3e75c49ec35c7111a6bd575",
}


def main() -> None:
    """Fetch what is missing and check every file."""
    MODEL_FOLDER.mkdir(parents=True, exist_ok=True)
    for name, wanted in FILES.items():
        path = MODEL_FOLDER / name
        if not path.exists():
            print(f"Downloading {name}")
            partial = path.with_suffix(".part")
            urllib.request.urlretrieve(SOURCE + name, partial)
            check(partial, wanted)
            partial.rename(path)
        check(path, wanted)
    print(f"The handwriting reader is ready in {MODEL_FOLDER}")


def check(path, wanted: str) -> None:
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != wanted:
            sys.exit(f"{path} is not the file that was tested. Delete it and try again.")


if __name__ == "__main__":
    main()
