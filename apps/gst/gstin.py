"""GSTIN checks: format, state code and the check character.

A GSTIN has 15 characters:

    24  ABCDE1234F  1  Z  X
    │   │           │  │  └ check character, computed from the first 14
    │   │           │  └── always "Z" for regular taxpayers
    │   │           └───── entity number for this PAN in this state (1-9, then A-Z)
    │   └───────────────── the PAN: 5 letters, 4 digits, 1 letter
    └───────────────────── state code (apps/gst/states.py)

The check character uses "Luhn mod 36": each of the first 14 characters is turned into
a number (0-9 stay, A=10 ... Z=35), every second one is doubled, and the result picks
the character that makes the total divisible by 36. A typing mistake in one character
(or two swapped neighbours) almost always breaks it, which is what we want to catch.

Special registrations (UN bodies, non-resident taxpayers, TDS/TCS) use other formats.
Suppliers like that are rare for our users; if one appears, it can be saved without a
GSTIN and the number put in the notes. Revisit if a pilot needs it.
"""

import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from .states import get_state

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_LENGTH = 15
_PATTERN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def normalise(value: str) -> str:
    """Upper case, without spaces or dashes: people type GSTINs in all sorts of ways."""
    return re.sub(r"[\s-]", "", value or "").upper()


def check_character(first_14: str) -> str:
    """The 15th character for the given first 14 (all must be 0-9 or A-Z)."""
    total = 0
    for index, char in enumerate(first_14):
        product = ALPHABET.index(char) * (2 if index % 2 else 1)
        total += product // 36 + product % 36
    return ALPHABET[(36 - total % 36) % 36]


def validate_gstin(value: str, state_code: str | None = None) -> str:
    """Return the normalised GSTIN, or raise ValidationError with a plain message.

    `state_code`: the state chosen in the same form. If given, the GSTIN must start
    with it, because a GSTIN belongs to one state.
    """
    gstin = normalise(value)
    if len(gstin) != GSTIN_LENGTH:
        raise ValidationError(
            _("A GSTIN has 15 characters. You entered %(count)s.") % {"count": len(gstin)},
            code="length",
        )
    if not _PATTERN.match(gstin):
        raise ValidationError(
            _(
                "This doesn't look like a GSTIN. It is 2 digits, then the 10-character "
                "PAN, then 3 more characters."
            ),
            code="format",
        )
    state = get_state(gstin[:2])
    if state is None:
        raise ValidationError(
            _("The first two digits (%(code)s) are not an Indian state code.")
            % {"code": gstin[:2]},
            code="state_unknown",
        )
    if state_code and gstin[:2] != state_code:
        chosen = get_state(state_code)
        raise ValidationError(
            _(
                "The first two digits are the state code. %(code)s is %(gstin_state)s, "
                "but you chose %(chosen_state)s."
            )
            % {
                "code": gstin[:2],
                "gstin_state": state.name,
                "chosen_state": chosen.name if chosen else state_code,
            },
            code="state_mismatch",
        )
    if check_character(gstin[:14]) != gstin[14]:
        raise ValidationError(
            _("The last character doesn't match the rest. Check the GSTIN for a typing mistake."),
            code="checksum",
        )
    return gstin
