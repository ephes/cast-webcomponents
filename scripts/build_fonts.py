r"""Build the web fonts of cast-webcomponents from the Computer Modern Unicode fonts.

Source: https://mirrors.ctan.org/fonts/cm-unicode/fonts/otf/ (version 0.7.0, SIL OFL 1.1)
  cmunorm.otf  CMU Concrete Roman               -> vordruck-entry.woff2
  cmunobx.otf  CMU Concrete Bold Extended Roman -> vordruck-entry-bold.woff2
  cmunoti.otf  CMU Concrete Italic              -> vordruck-entry-italic.woff2
  cmunssdc.otf CMU Sans Serif Demi Condensed    -> vordruck-label.woff2

Changes: subset to Latin, vertical metrics evened out so capitals sit in the
middle of the line, the tilde lowered from accent height to the height of the
minus sign, renamed (the OFL reserves "Computer Modern Unicode fonts").

Put the four .otf files next to this script, then run:
  uv run --with fonttools --with brotli python scripts/build_fonts.py \
    cast_webcomponents/static/cast_webcomponents/fonts
"""

import sys
from pathlib import Path

from fontTools import subset
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).parent
# Latin, Latin-1, Latin Extended-A, Romanian comma letters, typographic marks,
# euro, numero, minus, arrows used as text, fi/fl ligature code points.
UNICODES = subset.parse_unicodes(
    "0020-007E,00A0-017F,0218-021B,2010-2015,2018-201E,2020-2022,2026,2030,2032-2033,2039-203A,2044,"
    "20AC,2116,2122,2190-2193,2212,2248,2260,2264-2265"
)
FONTS = {
    "cmunorm.otf": ("vordruck-entry", "Vordruck Entry", "Regular", 400),
    "cmunobx.otf": ("vordruck-entry-bold", "Vordruck Entry", "Bold", 700),
    "cmunoti.otf": ("vordruck-entry-italic", "Vordruck Entry", "Italic", 400),
    "cmunssdc.otf": ("vordruck-label", "Vordruck Label", "Regular", 400),
}
ASCENT, DESCENT = 945, 255


def lower_tilde(font: TTFont) -> None:
    glyphs = font.getGlyphSet()
    tilde, minus = (font.getBestCmap()[ord(char)] for char in "~\u2212")
    middle = {}
    for glyph in (tilde, minus):
        pen = BoundsPen(glyphs)
        glyphs[glyph].draw(pen)
        middle[glyph] = (pen.bounds[1] + pen.bounds[3]) / 2
    pen = T2CharStringPen(font["hmtx"][tilde][0], glyphs)
    glyphs[tilde].draw(TransformPen(pen, (1, 0, 0, 1, 0, round(middle[minus] - middle[tilde]))))
    top = font["CFF "].cff[0]
    top.CharStrings[tilde] = pen.getCharString(private=top.Private, globalSubrs=top.GlobalSubrs)


def build(source: Path, target: Path, family: str, style: str, weight: int) -> None:
    font = TTFont(source)
    lower_tilde(font)
    options = subset.Options()
    options.layout_features = ["kern", "liga", "locl", "mark", "mkmk", "ccmp"]
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    options.name_languages = [0x409]
    options.hinting = False
    options.desubroutinize = False
    options.drop_tables += ["FFTM", "TeX "]
    options.notdef_outline = True
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=UNICODES)
    subsetter.subset(font)

    name = font["name"]
    postscript = f"{family}-{style}".replace(" ", "")
    for name_id, value in {
        0: "Copyright (C) 2003-2009 Andrey V. Panov. "
        "Modified for cast-webcomponents: subset, renamed, new vertical metrics.",
        1: family,
        2: style,
        3: f"cast-webcomponents:{postscript}",
        4: f"{family} {style}",
        6: postscript,
        13: "SIL Open Font License, Version 1.1",
        14: "https://openfontlicense.org",
    }.items():
        name.setName(value, name_id, 3, 1, 0x409)
    top = font["CFF "].cff
    top.fontNames[0] = postscript
    top[0].FullName = f"{family} {style}"
    top[0].FamilyName = family

    font["hhea"].ascent, font["hhea"].descent, font["hhea"].lineGap = ASCENT, -DESCENT, 0
    os2 = font["OS/2"]
    os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = ASCENT, -DESCENT, 0
    os2.usWinAscent, os2.usWinDescent = ASCENT, DESCENT
    os2.usWeightClass = weight
    font.flavor = "woff2"
    font.save(target)
    print(f"{target.name}: {target.stat().st_size} bytes, {len(font.getGlyphOrder())} glyphs")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for file_name, (stem, family, style, weight) in FONTS.items():
        build(HERE / file_name, out / f"{stem}.woff2", family, style, weight)
