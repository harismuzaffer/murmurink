"""Build testdata/handwriting: pages by known writers, split into source and held-out, plus bad inputs.

`source` pages are what the app may learn from. `heldout` pages are only for judging the result.
Run fetch_muharaf.py first and unpack SAQR into testdata/_downloads/saqr/x.
"""

import json
from pathlib import Path

import cv2
import numpy as np

from handwriting_sources import (ARCHIVE, CROPS, MODERN, MODERN_SOURCE_LINES, MUHARAF_ORIGINAL,
                                 MUHARAF_URL, SAQR_URL)

ROOT = Path(__file__).resolve().parent.parent / "testdata"
DOWNLOADS = ROOT / "_downloads"
SAQR = DOWNLOADS / "saqr/x/SAQR_Dataset"
OUTPUT = ROOT / "handwriting"
SEED = 20261227


def read(path):
    """Read a picture or fail."""
    image = cv2.imread(str(path))
    if image is None:
        raise FileNotFoundError(f"Missing or unreadable picture: {path}")
    return image


def save(folder, name, image, entry):
    """Write one picture and return its manifest row."""
    path = OUTPUT / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(path), image):
        raise OSError(f"Could not write {path}")
    return {"id": f"{folder}/{path.stem}", "file": str(path.relative_to(ROOT)), **entry}


def page_from_lines(lines):
    """Stack line pictures on white paper with margins, as one paragraph."""
    margin = 80
    width = max(line.shape[1] for line in lines) + 2 * margin
    height = sum(line.shape[0] for line in lines) + 2 * margin
    page = np.full((height, width, 3), 255, np.uint8)
    top = margin
    for line in lines:
        # Arabic is right-aligned, so every line ends at the same right margin.
        left = width - margin - line.shape[1]
        page[top:top + line.shape[0], left:left + line.shape[1]] = line
        top += line.shape[0]
    return page


def modern_pages():
    """Ballpoint on white paper: one paragraph per writer, split by line."""
    entries = []
    for writer, (student, category, lines) in MODERN.items():
        numbers = sorted(lines)
        parts = {"source": numbers[:MODERN_SOURCE_LINES], "heldout": numbers[MODERN_SOURCE_LINES:]}
        for split, chosen in parts.items():
            page = page_from_lines([read(SAQR / f"hw/{number:06}.png") for number in chosen])
            entries.append(save(writer, f"{split}_1.png", page, {
                "writer": writer, "split": split, "kind": "modern",
                "transcript": "\n".join(lines[number] for number in chosen),
                "transcript_checked": "by eye, every line",
                "source": SAQR_URL, "licence": "CC-BY-4.0",
                "source_item": f"{student} {category}, pairs {chosen[0]}-{chosen[-1]}",
                "note": "page reassembled from line crops of one scanned form"}))
    return entries


def crop(image, box):
    """Cut a (left, top, right, bottom) box given as shares of the picture size."""
    height, width = image.shape[:2]
    left, top, right, bottom = box
    return image[int(top * height):int(bottom * height), int(left * width):int(right * width)]


def archive_pages():
    """Real full pages, 19th to 20th century, several pages per writer."""
    entries = []
    for writer, (source_pages, heldout_pages) in ARCHIVE.items():
        for split, pages in (("source", source_pages), ("heldout", heldout_pages)):
            for number, page in enumerate(pages, start=1):
                path = DOWNLOADS / "muharaf" / f"{page}.jpg"
                image = read(path)
                if writer == "archive_6" and image.shape[1] > image.shape[0]:
                    # Some pages of this diary were scanned sideways.
                    image = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
                image = crop(image, CROPS.get(page, CROPS.get(writer, (0, 0, 1, 1))))
                entries.append(save(writer, f"{split}_{number}.jpg", image, {
                    "writer": writer, "split": split, "kind": "archive",
                    "transcript": path.with_suffix(".txt").read_text(encoding="utf-8"),
                    "transcript_checked": "as published; not re-checked",
                    "source": MUHARAF_URL, "original_source": MUHARAF_ORIGINAL,
                    "licence": "CC-BY-NC-SA (2.0 on Zenodo, 4.0 on the authors' Hugging Face copy)",
                    "source_item": page,
                    "note": "writer identity inferred: one document, one hand, checked by eye"}))
    return entries


def bad_inputs(entries):
    """Damage one modern page and one archive page, and add files that are not handwriting."""
    generator = np.random.default_rng(SEED)
    made = []
    sources = [row for row in entries if row["id"] in ("modern_2/source_1", "archive_1/source_1")]

    def add(name, image, expected, base=None, **extra):
        inherited = {key: base[key] for key in ("writer", "transcript", "source", "licence")} if base else {}
        made.append(save("bad", name, image, {
            "split": "bad", "derived_from": base["id"] if base else None, "expected": expected,
            **inherited, **extra}))

    for base in sources:
        tag = base["writer"]
        image = read(ROOT / base["file"])
        height, width = image.shape[:2]
        turn = cv2.getRotationMatrix2D((width / 2, height / 2), 7, 1)
        turned = cv2.warpAffine(image, turn, (width, height), borderValue=(255, 255, 255))
        add(f"{tag}_rotated7.jpg", turned, "accept after deskewing", base)
        add(f"{tag}_rotated90.jpg", cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE),
            "accept after turning, or a clear message", base)
        # A soft diagonal shadow down to 35% brightness, like a hand or phone over the page.
        across = np.linspace(-6, 6, width)[None, :] + np.linspace(-3, 3, height)[:, None]
        light = 0.35 + 0.65 / (1 + np.exp(-across))
        add(f"{tag}_shadow.jpg", (image * light[:, :, None]).astype(np.uint8), "accept", base)
        small = cv2.resize(image, (320, int(320 * height / width)), interpolation=cv2.INTER_AREA)
        add(f"{tag}_lowres.jpg", small, "reject: resolution too low", base)
        ruled = image.copy()
        for y in range(60, height, 70):
            cv2.line(ruled, (0, y), (width, y), (200, 150, 120), 2)
        add(f"{tag}_ruled.png", ruled, "accept; lines must not become part of letters", base)

    generated = {"source": "generated by build_handwriting.py", "licence": "none needed", "transcript": ""}
    paper = np.clip(generator.normal(245, 3, (1600, 1200, 3)), 0, 255).astype(np.uint8)
    add("blank.png", paper, "reject: no handwriting found", **generated)
    add("photo.png", read(DOWNLOADS / "photo/astronaut.png"), "reject: not handwriting",
        source="scikit-image data/astronaut.png (NASA portrait S99-05017)", licence="public domain",
        transcript="")
    printed = page_from_lines([read(SAQR / f"gt/{number:06}.png") for number in range(393, 398)])
    add("printed.png", printed, "accept or warn; this is printed text, not handwriting",
        source=SAQR_URL, licence="CC-BY-4.0", transcript=None)

    good = (ROOT / sources[0]["file"]).read_bytes()
    broken_files = {
        "truncated.png": (good[:len(good) // 3], "reject: damaged file"),
        "corrupt.jpg": (generator.bytes(20000), "reject: not a picture"),
        "empty.png": (b"", "reject: empty file"),
    }
    for name, (content, expected) in broken_files.items():
        (OUTPUT / "bad" / name).write_bytes(content)
        made.append({"id": f"bad/{Path(name).stem}", "file": f"handwriting/bad/{name}", "split": "bad",
                     "derived_from": None, "expected": expected, **generated})
    return made


def main():
    """Build all pages and write testdata/handwriting/manifest.jsonl."""
    entries = modern_pages() + archive_pages()
    entries += bad_inputs(entries)
    with open(OUTPUT / "manifest.jsonl", "w", encoding="utf-8") as file:
        for entry in entries:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"{len(entries)} files for {len(MODERN) + len(ARCHIVE)} writers")


if __name__ == "__main__":
    main()
