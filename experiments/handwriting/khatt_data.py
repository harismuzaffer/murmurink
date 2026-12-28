"""Reads KHATT paragraph images and their line-broken text."""
from pathlib import Path

import cv2

ROOT = Path(__file__).parent / "data" / "khatt"


def load(writer, paragraph):
    """Paragraphs 1 and 4 are the same set passage; 2 and 3 are unique to the writer."""
    name = f"AHTD3A{writer:04d}_Para{paragraph}"
    image_path = ROOT / "img" / "proc_images" / f"{name}.jpg"
    if not image_path.exists():
        return None, None
    image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    path = ROOT / "txt" / "proc_text" / f"{name}.txt"
    if not path.exists():
        return None, None
    lines = path.read_text("cp1256").replace("#", "").splitlines()
    return image, [" ".join(l.split()) for l in lines if l.strip()]
