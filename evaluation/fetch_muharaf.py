"""Download candidate Muharaf pages: documents with several pages in one hand.

Only the needed row groups are read over HTTP, not the whole 3 GB dataset. Each page is saved
as testdata/_downloads/muharaf/<page id>.jpg with its transcript beside it.
"""

import io
import re
from pathlib import Path

import fsspec
import pyarrow.parquet as parquet
from PIL import Image

OUTPUT = Path(__file__).resolve().parent.parent / "testdata/_downloads/muharaf"
FILE = ("https://huggingface.co/datasets/TheRealOKAI/muharaf-public-pages"
        "/resolve/main/data/train-0000{}-of-00007.parquet")
GROUPS = {0: [3], 2: [0, 4], 3: [0, 2, 3], 4: [3], 5: [1, 2], 6: [0, 1, 2, 3]}
DOCUMENTS = ("JoM_Kobayat", "KJoseph", "ME_21", "Oussani", "ST1A_409", "ST1A_197", "TAttallah2020",
             "YS_2F_015", "YS_2F_022", "YS_4A_011", "kc0061", "kc0066", "AR56_01", "AR56_03", "FC2C_11")


def main():
    """Fetch and save every page that belongs to a candidate document."""
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for number, groups in GROUPS.items():
        with fsspec.open(FILE.format(number)) as remote:
            table = parquet.ParquetFile(remote)
            for group in groups:
                for row in table.read_row_group(group).to_pylist():
                    if not any(document in row["id"] for document in DOCUMENTS):
                        continue
                    # Page ids come from an untrusted file, so keep only safe characters.
                    name = re.sub(r"[^\w-]", "_", row["id"])
                    image = Image.open(io.BytesIO(row["image"]["bytes"])).convert("RGB")
                    image.thumbnail((2400, 2400))  # plenty for handwriting, and keeps files small
                    image.save(OUTPUT / f"{name}.jpg", quality=92)
                    (OUTPUT / f"{name}.txt").write_text(row["text"], encoding="utf-8")
                print(f"file {number}, group {group} done", flush=True)


if __name__ == "__main__":
    main()
