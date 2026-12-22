"""Document numbers per business (brief 6.5): ITEM-0001 now, PO/2026-27/0001 in Phase 4.

The danger is two people saving at the same moment and getting the same number. So
`take_number` locks the business's DocumentSequence row (`select_for_update()`): the
second request waits until the first transaction has finished, then reads the next
number. Call it inside the transaction that saves the document, so a document that
fails to save gives its number back (the whole transaction rolls back).
"""

from datetime import date
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from django_scopes import scope

from .models import DocumentSequence


def take_number(business, doc_type: str, financial_year: str = "") -> int:
    """The next number for this kind of document, starting at 1."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("take_number() must run inside the saving transaction.")
    with scope(business=business):
        # Make the row if this is the first number ever. ignore_conflicts: if another
        # request makes it at the same moment, nothing fails; we lock theirs below.
        DocumentSequence.objects.bulk_create(
            [DocumentSequence(business=business, doc_type=doc_type, financial_year=financial_year)],
            ignore_conflicts=True,
        )
        sequence = (
            DocumentSequence.objects.for_business(business)
            .select_for_update()
            .get(doc_type=doc_type, financial_year=financial_year)
        )
        number = sequence.next_number
        sequence.next_number = number + 1
        sequence.save(update_fields=["next_number", "updated_at"])
    return number


def financial_year(day: date, start_month: int = 4) -> str:
    """The financial year a day falls in, as printed in numbers: "2026-27".

    India's runs April to March, so 15 March 2027 is still in 2026-27. A business whose
    year starts in January gets a plain "2027".
    """
    if not 1 <= start_month <= 12:
        raise ValueError("start_month must be 1 to 12")
    if start_month == 1:
        return str(day.year)
    first = day.year if day.month >= start_month else day.year - 1
    return f"{first}-{(first + 1) % 100:02d}"


def business_today(business) -> date:
    """Today's date where the business is (Asia/Kolkata unless set otherwise)."""
    return timezone.localdate(timezone=ZoneInfo(business.timezone))


def format_number(prefix: str, year: str, number: int) -> str:
    """("PO", "2026-27", 1) -> "PO/2026-27/0001". At least four digits; more if needed."""
    parts = [prefix, year, f"{number:04d}"]
    return "/".join(part for part in parts if part)
