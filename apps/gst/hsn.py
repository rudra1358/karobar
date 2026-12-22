"""HSN codes: the goods classification printed on GST documents.

An HSN code has 4, 6 or 8 digits (the longer, the more specific). Turnover rules decide
how many digits a business must print; we accept any of the three and leave the choice
to the owner. People copy codes with spaces or dots ("8471 30" or "8471.30"), so those
are removed first.
"""

import re

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

_SEPARATORS = re.compile(r"[\s.\-]")


def clean_hsn(value: str) -> str:
    """The HSN code as digits only, or "" for an empty value. Raises ValidationError."""
    code = _SEPARATORS.sub("", value or "")
    if not code:
        return ""
    if not code.isascii() or not code.isdigit():
        raise ValidationError(_("An HSN code has only digits."), code="hsn_digits")
    if len(code) not in (4, 6, 8):
        raise ValidationError(
            _("An HSN code has 4, 6 or 8 digits. This one has %(count)s.") % {"count": len(code)},
            code="hsn_length",
        )
    return code
