"""Indian number formatting: lakh and crore grouping (D-012).

    format_indian(Decimal("12345678.5"))  -> "1,23,45,678.50"
    format_inr(Decimal("125000"))         -> "₹1,25,000.00"

Why our own code: Django has no en-IN or Gujarati locale, and USE_THOUSAND_SEPARATOR
would also put commas into years and IDs. Every screen, PDF, export and WhatsApp text
uses these two functions, so money looks the same everywhere.

Rules:
- Only Decimal, int or a numeric string. A float raises TypeError: floats can't hold
  most rupee amounts exactly (0.1 + 0.2 != 0.3).
- Rounding is half-up (2.345 -> 2.35), the way people round by hand.
- Western digits 0-9 in every language (D-021).
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

RUPEE = "₹"


def _to_decimal(value: Decimal | int | str) -> Decimal:
    if isinstance(value, float):
        raise TypeError("Use Decimal for money and quantities, never float.")
    if isinstance(value, bool):
        raise TypeError("A bool is not a number here.")
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Not a number: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"Not a finite number: {value!r}")
    return number


def group_indian(digits: str) -> str:
    """Put Indian commas into a string of digits: "12345678" -> "1,23,45,678"."""
    if len(digits) <= 3:
        return digits
    head, last3 = digits[:-3], digits[-3:]
    pairs = []
    while len(head) > 2:
        pairs.insert(0, head[-2:])
        head = head[:-2]
    if head:
        pairs.insert(0, head)
    return ",".join([*pairs, last3])


def format_indian(value: Decimal | int | str, places: int = 2) -> str:
    """A number with Indian grouping and exactly `places` decimals."""
    if not 0 <= places <= 6:
        raise ValueError("places must be between 0 and 6")
    number = _to_decimal(value)
    quantum = Decimal(1).scaleb(-places)  # places=2 -> Decimal("0.01")
    rounded = number.quantize(quantum, rounding=ROUND_HALF_UP)
    negative = rounded < 0  # after rounding, so -0.001 shows as 0.00, not -0.00
    integer_part, _, fraction = f"{abs(rounded):f}".partition(".")
    text = group_indian(integer_part)
    if places:
        text = f"{text}.{fraction}"
    return f"-{text}" if negative else text


def format_inr(value: Decimal | int | str, places: int = 2) -> str:
    """A rupee amount: "₹1,25,000.00", or "-₹500.00" for a negative amount."""
    text = format_indian(value, places)
    if text.startswith("-"):
        return f"-{RUPEE}{text[1:]}"
    return f"{RUPEE}{text}"


def format_quantity(value: Decimal | int | str) -> str:
    """A stock quantity as people write it: Indian grouping, at most 3 decimals, and
    no trailing zeros. 2.500 kg -> "2.5", 1250.000 pcs -> "1,250", -3 -> "-3"."""
    text = format_indian(value, 3)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def format_phone(number) -> str:
    """A PhoneNumber as people write it: Indian numbers as "98123 00050" (no +91 or
    leading 0), others in international form ("+44 20 7946 0000")."""
    if not number:
        return ""
    if number.country_code == 91:
        digits = str(number.national_number)
        if len(digits) == 10:
            return f"{digits[:5]} {digits[5:]}"
        return digits
    return number.as_international
