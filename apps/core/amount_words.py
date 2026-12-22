"""A rupee amount in words, Indian system: "Rupees One Lakh Twenty Thousand Only".

Purchase order PDFs print the total in figures and in words (brief 8.5), as Indian
invoices do. The Indian system groups by thousand, lakh (1,00,000) and crore
(1,00,00,000); above 99 crore the crore count itself is said in words again
("Two Thousand Crore").

English only until a native speaker reviews Gujarati and Hindi number words (D-013):
those languages have a separate word for every number from 1 to 99, and a wrong word on
a purchase order would look careless. The PDF prints this English line in every language
until then.
"""

from decimal import ROUND_HALF_UP, Decimal

ONES = [
    "Zero",
    "One",
    "Two",
    "Three",
    "Four",
    "Five",
    "Six",
    "Seven",
    "Eight",
    "Nine",
    "Ten",
    "Eleven",
    "Twelve",
    "Thirteen",
    "Fourteen",
    "Fifteen",
    "Sixteen",
    "Seventeen",
    "Eighteen",
    "Nineteen",
]
TENS = ["_", "_", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _below_100(n: int) -> str:
    if n < 20:
        return ONES[n]
    tens, ones = divmod(n, 10)
    return TENS[tens] + (f" {ONES[ones]}" if ones else "")


def _below_1000(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        parts.append(f"{ONES[hundreds]} Hundred")
    if rest:
        parts.append(_below_100(rest))
    return " ".join(parts)


def number_words(n: int) -> str:
    """A whole number in words, Indian system. 0 -> "Zero"."""
    if n < 0:
        raise ValueError("Only amounts of zero or more.")
    if n == 0:
        return ONES[0]
    crore, rest = divmod(n, 10**7)
    lakh, rest = divmod(rest, 10**5)
    thousand, rest = divmod(rest, 1000)
    parts = []
    if crore:
        parts.append(f"{number_words(crore)} Crore")
    if lakh:
        parts.append(f"{_below_100(lakh)} Lakh")
    if thousand:
        parts.append(f"{_below_100(thousand)} Thousand")
    if rest:
        parts.append(_below_1000(rest))
    return " ".join(parts)


def rupees_in_words(amount: Decimal) -> str:
    """Decimal("125000.50") -> "Rupees One Lakh Twenty Five Thousand and Fifty Paise Only"."""
    if isinstance(amount, float):
        raise TypeError("Use Decimal for money, never float.")
    amount = Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount < 0:
        raise ValueError("Only amounts of zero or more.")
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    text = f"Rupees {number_words(rupees)}"
    if paise:
        text += f" and {_below_100(paise)} Paise"
    return f"{text} Only"
