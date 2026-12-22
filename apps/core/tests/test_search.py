import pytest

from apps.core.search import normalize


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("PVC Pipe  1 inch", "pvc pipe 1 inch"),
        ("STRASSE", "strasse"),
        # Gujarati: the virama joins શ and ર into શ્ર; without it the letters stand apart.
        ("શ્રી ગણેશ", "શરી ગણેશ"),
        # Hindi with a nukta, written precomposed (U+0958) or as क + nukta: same result.
        ("\u0958\u093e\u0917\u091c", "\u0915\u093e\u0917\u091c"),
        ("\u0915\u093c\u093e\u0917\u091c", "\u0915\u093e\u0917\u091c"),
        # Invisible joiners copied from WhatsApp disappear.
        ("क्\u200dष", "कष"),
    ],
)
def test_normalize(text, expected):
    assert normalize(text) == expected


def test_typed_without_virama_matches_the_stored_name():
    assert normalize("શ્રી") == normalize("શરી")
    assert normalize("श्री") == normalize("शरी")


def test_normalize_joins_parts_and_skips_empty_ones():
    assert normalize("Cement", "", "સિમેન્ટ", "C-01") == "cement સિમેનટ c-01"
