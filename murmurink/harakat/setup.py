"""Fetch the model that adds harakat: `uv run python -m murmurink.harakat.setup`.

Needs a network connection, once. The app itself never uses the network.
"""
import hashlib
import json
import sys
import tempfile
import urllib.request
from pathlib import Path

# Ichkil by Maaouia BenHamed, MIT licence. Only the weights are used, not the code that comes with them.
VERSION = "v0.3.0"
SOURCE = f"https://huggingface.co/ichkil/ichkil/resolve/{VERSION}/ichkil.pt"
SHA256 = "645666bbad5d527ad18a66e0f8385b01a8b6d609cbc992c8087620e718f8d86c"
SIZE = 22_266_065
FOLDER = Path(__file__).resolve().parents[2] / "models" / "harakat"
WEIGHTS, CHARACTERS, STAMP = "model.safetensors", "characters.json", "version.txt"
LICENCE = f"""Ichkil {VERSION}, a model that adds harakat to Arabic text. https://huggingface.co/ichkil/ichkil
MIT licence, stated on that page. Author: Maaouia BenHamed.
The weights are unchanged; only the file format is different.
"""


class SetupError(Exception):
    """The model could not be installed; the message says why."""


def installed(folder: Path = FOLDER) -> bool:
    """Whether the complete, current model is in place."""
    stamp = folder / STAMP
    return stamp.exists() and stamp.read_text().strip() == SHA256 and all(
        (folder / name).exists() for name in (WEIGHTS, CHARACTERS))


def download(target: Path, source: str = SOURCE) -> None:
    """Fetch the file and check that it is the one this app was tested with."""
    try:
        with urllib.request.urlopen(source, timeout=60) as response:
            data = response.read(SIZE + 1)
    except OSError as error:
        raise SetupError(f"The download failed: {error}") from error
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SetupError("The downloaded file is not the one this version of Murmurink was tested with")
    target.write_bytes(data)


def convert(checkpoint: Path, folder: Path) -> None:
    """Store the weights without pickle, so that the app needs neither torch nor trust to read them."""
    import torch
    from safetensors.numpy import save_file
    # `weights_only` refuses anything but numbers and plain containers, so the file cannot run code.
    model = torch.load(checkpoint, map_location="cpu", weights_only=True)
    save_file({name: weights.numpy() for name, weights in model["model_state"].items()}, folder / WEIGHTS)
    (folder / CHARACTERS).write_text(json.dumps(model["sym2id"], ensure_ascii=False), encoding="utf-8")


def install(folder: Path = FOLDER) -> None:
    """Download, check, convert and put everything in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / STAMP).unlink(missing_ok=True)  # a half-finished installation must not look complete
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        fresh = Path(temporary)
        print(f"Downloading Ichkil {VERSION} (22 MB)...", flush=True)
        download(fresh / "ichkil.pt")
        convert(fresh / "ichkil.pt", fresh)
        for name in (WEIGHTS, CHARACTERS):
            (fresh / name).chmod(0o644)  # on the server another user reads it
            (fresh / name).replace(folder / name)  # replaces in one step: a running app may have the old one open
    (folder / "LICENCE.txt").write_text(LICENCE, encoding="utf-8")
    (folder / STAMP).write_text(SHA256 + "\n")


def main() -> None:
    """Install unless it is already done."""
    if installed():
        print(f"The harakat model is already installed in {FOLDER}")
        return
    try:
        install()
    except SetupError as error:
        sys.exit(f"Setup failed. {error}")
    print(f"Done. Installed in {FOLDER}")


if __name__ == "__main__":
    main()
