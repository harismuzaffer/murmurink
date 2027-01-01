"""Install the reader for English handwriting. `python -m murmurink.handwriting.download` calls it."""
from murmurink.handwriting.english.reader import MODEL_FOLDER
from murmurink.handwriting.installed import is_installed

SOURCE = "https://huggingface.co/PaddlePaddle/PP-OCRv6_small_rec_onnx/resolve/b8f84f0b80c529de40b4fbb3544b84fa7233a513/"
# The files that were tested. A changed file is refused.
FILES = {
    "inference.yml": "ab078671bb49f06228eadccd34f1bb501e157f7a047095ffb943ba81512c77d1",
    "inference.onnx": "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634",
}


def install(fetch) -> None:
    """Make the reader. `fetch(address, path, checksum)` gets and checks a published file."""
    if is_installed("en"):
        return
    for name, wanted in FILES.items():
        fetch(SOURCE + name, MODEL_FOLDER / name, wanted)
    from murmurink.handwriting.english.convert import convert  # here, because the app runs without the package onnx
    convert(MODEL_FOLDER)
    for name in FILES:  # 21 MB that nothing reads any more
        (MODEL_FOLDER / name).unlink()
