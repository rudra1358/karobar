"""Build the web fonts in static/fonts/ from the Anek variable fonts in docs/design/fonts/.

For each script (Latin, Devanagari, Gujarati) and weight (400, 600, 700):
  1. pin the variable font to that weight and normal width (a "static instance"),
  2. keep only the characters of that script (a "subset"), with all OpenType layout
     features, so Gujarati and Hindi conjuncts and tabular numbers still work,
  3. save as WOFF2 (compressed for the web).

Static files instead of one variable file: smaller downloads, and WeasyPrint ignores
font-weight ranges (D-022). The CSS in static/css/fonts.css uses the same ranges.

Run (Windows):  uv run python tools/build_fonts.py
Run (Docker):   docker compose run --rm web python tools/build_fonts.py
"""

from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "docs" / "design" / "fonts"
TARGET = ROOT / "static" / "fonts"

WEIGHTS = (400, 600, 700)

# Unicode ranges per file. Keep in sync with static/css/fonts.css.
# These are the CSS ranges: the rupee sign is listed only for Latin, so the faces
# never overlap on it in browsers (see INDIC_EXTRAS for what the Indic files also hold).
RANGES = {
    "latin": [
        (0x0000, 0x00FF),  # Basic Latin + Latin-1 (digits, punctuation, multiply/divide signs)
        (0x0131, 0x0131),
        (0x0152, 0x0153),
        (0x02BB, 0x02BC),
        (0x02C6, 0x02C6),
        (0x02DA, 0x02DA),
        (0x02DC, 0x02DC),
        (0x2000, 0x206F),  # general punctuation: dashes, quotes, ellipsis
        (0x20B9, 0x20B9),  # ₹
        (0x2122, 0x2122),
        (0x2190, 0x2193),  # arrows
        (0x2212, 0x2212),  # minus sign
        (0xFEFF, 0xFEFF),
        (0xFFFD, 0xFFFD),
    ],
    "devanagari": [
        (0x0900, 0x097F),
        (0x1CD0, 0x1CF9),
        (0x200C, 0x200D),  # zero-width non-joiner / joiner: they control conjuncts
        (0x25CC, 0x25CC),  # dotted circle, shown for a lone vowel sign
        (0xA830, 0xA839),
        (0xA8E0, 0xA8FF),
    ],
    "gujarati": [
        (0x0A80, 0x0AFF),
        (0x200C, 0x200D),
        (0x25CC, 0x25CC),
        (0xA830, 0xA839),
    ],
}

# Extra characters stored in the Devanagari and Gujarati files but NOT listed in their
# CSS unicode-range. Browsers take these from the Latin file (per character), so
# English pages never download the Indic files. WeasyPrint (PDFs) shapes a whole
# Gujarati or Hindi run, spaces and commas included, with one file: without these,
# every space in a Gujarati PDF line printed as a missing-glyph box (found in the
# Phase 1 re-run of docs/research/weasyprint-test/po-test-anek-families.html).
INDIC_EXTRAS = [
    (0x0020, 0x0040),  # space, punctuation, digits
    (0x005B, 0x0060),
    (0x007B, 0x007E),
    (0x00A0, 0x00A0),  # no-break space
    (0x00B7, 0x00B7),  # middle dot
    (0x2013, 0x2014),  # dashes
    (0x2018, 0x201D),  # quotes
    (0x2026, 0x2026),  # ellipsis
    (0x20B9, 0x20B9),  # ₹
]

SOURCES = {
    "latin": "AnekLatin-VF.ttf",
    "devanagari": "AnekDevanagari-VF.ttf",
    "gujarati": "AnekGujarati-VF.ttf",
}


def codepoints(script: str) -> list[int]:
    ranges = RANGES[script] + (INDIC_EXTRAS if script != "latin" else [])
    return [cp for start, end in ranges for cp in range(start, end + 1)]


def build_one(script: str, weight: int) -> Path:
    font = TTFont(SOURCE / SOURCES[script])
    static = instancer.instantiateVariableFont(
        font, {"wght": weight, "wdth": 100}, updateFontNames=False
    )

    options = subset.Options()
    options.layout_features = ["*"]  # keep every feature: conjuncts, marks, tnum, ...
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.notdef_outline = True
    options.glyph_names = False
    options.hinting = False  # browsers on Android ignore TrueType hinting; saves bytes
    options.flavor = "woff2"

    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=codepoints(script))
    subsetter.subset(static)

    out = TARGET / f"anek-{script}-{weight}.woff2"
    static.flavor = "woff2"
    static.save(out)
    return out


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for script in SOURCES:
        for weight in WEIGHTS:
            out = build_one(script, weight)
            print(f"{out.relative_to(ROOT)}  {out.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
