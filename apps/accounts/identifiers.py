"""What people type in the "Mobile number or email" box, turned into one standard form.

"98765 43210", "+91 98765-43210" and "09876543210" are the same person, so they must
find the same account and count towards the same lockout. Emails ignore case.
"""

from django.conf import settings
from phonenumber_field.phonenumber import to_python


def normalise_login(value: str | None) -> str:
    """Return an E.164 phone number ("+919876543210"), a lower-case email, or "".

    Anything that is neither (a typo, a short number) comes back lower-cased and
    trimmed, so lockouts still count it consistently; it simply matches no account.
    """
    text = (value or "").strip()
    if not text:
        return ""
    if "@" in text:
        return text.lower()
    number = to_python(text, region=settings.PHONENUMBER_DEFAULT_REGION)
    if number is not None and number.is_valid():
        return number.as_e164
    return text.lower()
