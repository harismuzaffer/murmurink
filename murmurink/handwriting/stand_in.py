"""Stand-in handwriting: draws words with an installed Arabic font, slightly tilted by the seed.

It does not learn anything. The page only decides which font is used, so that two different
pages usually give two different "handwritings".
"""
import io
import json
import random
import time
import zlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from murmurink.handwriting import PageProblem, WordInk

FONTS = [
    "/usr/share/fonts/paktype-naskh-basic-fonts/PakTypeNaskhBasic.ttf",
    "/usr/share/fonts/google-droid-sans-fonts/DroidKufi-Regular.ttf",
    "/usr/share/fonts/vazirmatn-vf-fonts/Vazirmatn[wght].ttf",
    "/usr/share/fonts/google-noto-vf/NotoNaskhArabic[wght].ttf",
]
FONT_SIZE = 60
MARGIN = 24  # room for the tilt and for tails that leave the font's box
INK = (28, 44, 92)
LEARNING_SECONDS = 3
BLANK_CONTRAST = 40  # grey levels between the paper and the darkest marks


class FontProfile:
    """A font that plays the part of somebody's handwriting."""

    line_height = FONT_SIZE * 2.0

    def __init__(self, font_path, language="ar"):
        self.language = language
        self.font_path = str(font_path)
        self.font = ImageFont.truetype(self.font_path, FONT_SIZE, layout_engine=ImageFont.Layout.RAQM)

    def draw_word(self, word, seed):
        """Draw a word; the seed changes its tilt a little."""
        tilt = random.Random(zlib.crc32(f"{word}|{seed}".encode())).uniform(-2.5, 2.5)
        direction = "ltr" if self.language == "en" else "rtl"
        advance = self.font.getlength(word, direction=direction)
        ascent, descent = self.font.getmetrics()
        size = (int(advance) + 2 * MARGIN, ascent + descent + 2 * MARGIN)
        baseline = ascent + MARGIN
        mask = Image.new("L", size)
        ImageDraw.Draw(mask).text((MARGIN, baseline), word, fill=255, font=self.font, anchor="ls", direction=direction)
        mask = mask.rotate(tilt, Image.Resampling.BILINEAR, center=(size[0] / 2, baseline))
        left, top, right, bottom = mask.getbbox() or (0, 0, 1, 1)
        mask = mask.crop((left, top, right, bottom))
        ink = Image.new("RGBA", mask.size, INK)
        ink.putalpha(mask)
        png = io.BytesIO()
        ink.save(png, "PNG", compress_level=1)
        return WordInk(png.getvalue(), *mask.size, baseline=baseline - top, advance=float(mask.width))

    def save(self, folder):
        """Write the profile into an existing folder."""
        (Path(folder) / "profile.json").write_text(json.dumps({"font": self.font_path, "language": self.language}))


def languages():
    """All that the page knows."""
    return ["ar", "en", "ur"]


def learn(pages, texts, progress, language="ar"):
    """Wait a little, as the real method does, then pick a font from the look of the pages."""
    for number, page in enumerate(pages, start=1):
        if float(page.max()) - float(page.min()) < BLANK_CONTRAST:
            raise PageProblem("blank_page", number)
    steps = 30
    for step in range(steps):
        progress(step / steps)
        time.sleep(LEARNING_SECONDS / steps)
    progress(1.0)
    installed = [font for font in FONTS if Path(font).exists()]
    if not installed:
        raise RuntimeError("The stand-in handwriting found none of its fonts on this computer")
    return FontProfile(installed[zlib.crc32(b"".join(page.tobytes() for page in pages)) % len(installed)], language)


def load(folder):
    """Read a profile written by `FontProfile.save`."""
    saved = json.loads((Path(folder) / "profile.json").read_text())
    return FontProfile(saved["font"], saved.get("language", "ar"))
