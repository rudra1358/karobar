"""Document numbers per business (brief 6.5): ITEM-0001 now, PO/2026-27/0001 in Phase 4.

The danger is two people saving at the same moment and getting the same number. So
`take_number` locks the business's DocumentSequence row (`select_for_update()`): the
second request waits until the first transaction has finished, then reads the next
number. Call it inside the transaction that saves the document, so a document that
fails to save gives its number back (the whole transaction rolls back).
"""

from django.db import transaction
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
