"""Make the small web versions of the ready-made handwriting styles in web/fonts/.

Needed only when a font changes. The app never runs this, and fontTools is not a dependency of it:

    uvx --from 'fonttools[woff]' python tools/make_web_fonts.py <folder with the downloaded TTF files>

docs/DEPENDENCIES.md says where the files come from. tests/handwriting/test_web_fonts.py checks the result.
"""
import sys
from pathlib import Path

from fontTools import subset
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

OUT = Path(__file__).resolve().parents[1] / "web" / "fonts"
PUNCTUATION = [*range(0x20, 0x41), *range(0x5B, 0x61), *range(0x7B, 0x7F), 0xA0, 0xAB, 0xB7, 0xBB, *range(0x2010, 0x2028), 0x2030, 0x20AC]
LATIN = [*range(0x20, 0x7F), *range(0xA0, 0x180), 0x218, 0x219, 0x21A, 0x21B, 0x1E9E]
# The whole main block, for all its languages; the joining forms and ligatures follow from the font's own rules.
ARABIC = [*range(0x600, 0x700), 0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0xFDFA, 0xFDF2]

# name of the result: the downloaded file, its characters, and the weight if it has several
FONTS = {
    "caveat": ("Caveat[wght].ttf", LATIN + PUNCTUATION, 450),
    "homemade-apple": ("homemadeapple.ttf", LATIN + PUNCTUATION, None),
    "mynerve": ("Mynerve-Regular.ttf", LATIN + PUNCTUATION, None),
    "amiri": ("Amiri-Regular.ttf", ARABIC + PUNCTUATION, None),
    "aref-ruqaa": ("ArefRuqaa-Regular.ttf", ARABIC + PUNCTUATION, None),
    "noto-nastaliq-urdu": ("NotoNastaliqUrdu[wght].ttf", ARABIC + PUNCTUATION, 400),
}


def make(name, source, characters, weight):
    font = TTFont(source)
    if weight:
        font = instancer.instantiateVariableFont(font, {"wght": weight})
    options = subset.Options(hinting=False, name_IDs=["*"], notdef_outline=True)
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=characters)
    subsetter.subset(font)
    font.flavor = "woff2"
    font.save(OUT / f"{name}.woff2")
    print(f"{name}: {source.stat().st_size / 1000:.0f} KB -> {(OUT / f'{name}.woff2').stat().st_size / 1000:.0f} KB")


def make_line_font():
    """Our own font with nothing but a space. It comes first for all writing on the page.

    A browser takes the height of a line and the place of its baseline from the first font. So no style, and no style
    that is loaded late, can move a line. The heights are those of Noto Naskh Arabic, the normal font of the page.
    """
    pen = TTGlyphPen(None)
    pen.moveTo((50, 0))
    for corner in [(50, 600), (450, 600), (450, 0)]:
        pen.lineTo(corner)
    pen.closePath()
    build = FontBuilder(1000, isTTF=True)
    build.setupGlyphOrder([".notdef", "space"])
    build.setupCharacterMap({0x20: "space", 0xA0: "space"})
    build.setupGlyf({".notdef": pen.glyph(), "space": TTGlyphPen(None).glyph()})
    build.setupHorizontalMetrics({".notdef": (500, 50), "space": (260, 0)})
    build.setupHorizontalHeader(ascent=1069, descent=-634)
    build.setupNameTable({"familyName": "Murmurink Line", "styleName": "Regular"})
    build.setupOS2(sTypoAscender=1069, sTypoDescender=-634, sTypoLineGap=0, usWinAscent=1069, usWinDescent=634)
    build.setupPost()
    build.font.flavor = "woff2"
    build.save(OUT / "khatt-line.woff2")


if __name__ == "__main__":
    make_line_font()
    folder = Path(sys.argv[1])
    for name, (file, characters, weight) in FONTS.items():
        make(name, next(path for path in folder.rglob("*.ttf") if path.name == file), characters, weight)
