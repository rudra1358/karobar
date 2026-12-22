"""Text normalised for search, so Gujarati and Hindi names match reliably (D-014).

People type the same word in slightly different ways: with or without a virama
(the mark that joins letters into a conjunct), with or without a nukta (the dot under
ज़ or ફ઼), with invisible joiner characters copied from WhatsApp, or in another case.
PostgreSQL's trigram matching also splits Indic words at those marks. So each
searchable row keeps a `search_text` column made by `normalize()`, and the search box
runs the same function on what was typed. Then "શ્રી" matches "શરી" typed without the
virama, and "PVC" matches "pvc".

Steps:
1. NFC: one standard Unicode form (also splits letters like क़ into क + nukta).
2. casefold: "PVC" -> "pvc" (stronger than lower()).
3. remove viramas, nuktas, ZWJ and ZWNJ.
4. collapse runs of spaces.
"""

import unicodedata

_REMOVE = dict.fromkeys(
    map(
        ord,
        (
            "\u094d",  # Devanagari virama
            "\u093c",  # Devanagari nukta
            "\u0acd",  # Gujarati virama
            "\u0abc",  # Gujarati nukta
            "\u200c",  # zero-width non-joiner
            "\u200d",  # zero-width joiner
        ),
    )
)


def normalize(*parts: str) -> str:
    """Join the non-empty parts with spaces and normalise them for searching."""
    text = " ".join(part for part in parts if part)
    text = unicodedata.normalize("NFC", text).casefold().translate(_REMOVE)
    return " ".join(text.split())
