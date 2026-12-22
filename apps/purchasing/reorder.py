"""Reorder what is low (brief 8.5): one draft order for each supplier, from the items that are
low or out of stock.

    candidates()     the low items, each with what is already on order and a suggested quantity
    create_drafts()  the chosen ones -> one draft per supplier, all or nothing

Only drafts are made. The owner looks at each one, fills in what is missing and sends it, so
nothing goes to a supplier by mistake.

How much to suggest. The item's "Usual order quantity" if it has one. Otherwise enough to
get back to twice the reorder level, counting what is on the way: with a level of 100, 30 in
stock and 50 coming, that is 200 - 30 - 50 = 120. Without a reorder level there is nothing to
go by, and the box is empty.

"On order" counts drafts and orders waiting for approval too. Otherwise someone who presses
the button twice, or forgot yesterday's draft, would order everything a second time.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, OuterRef, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils.translation import gettext as _
from django_scopes import scope

from apps.businesses.idempotency import claim
from apps.inventory import item_list as listing
from apps.inventory.models import Item, Location
from apps.suppliers.models import Supplier

from . import orders
from .models import FINISHED_STATUSES, PurchaseOrder, PurchaseOrderLine

ZERO = Decimal("0")
LIMIT = 100  # items on the page; the emptiest first


@dataclass(frozen=True)
class Candidate:
    item: Item  # with in_stock
    on_order: Decimal
    supplier: Supplier | None  # the usual one, if it's still in use
    suggested: Decimal | None

    @property
    def enough_coming(self) -> bool:
        """What is on the way lifts it above the reorder level: no need to order more."""
        return self.on_order > 0 and self.item.in_stock + self.on_order > self.item.reorder_level

    @property
    def status(self) -> str:
        return listing.status(self.item)


def pending_lines(business):
    """Order lines still waiting for goods, on every order that isn't finished."""
    return (
        PurchaseOrderLine.objects.for_business(business)
        .exclude(order__status__in=FINISHED_STATUSES)
        .filter(received__lt=F("quantity"))
    )


def candidates(business, *, language: str = "en") -> list[Candidate]:
    with scope(business=business):
        coming = (
            pending_lines(business)
            .filter(item=OuterRef("pk"))
            .order_by()
            .values("item")
            .annotate(total=Sum(F("quantity") - F("received")))
            .values("total")
        )
        found = (
            listing.items(business, listing.Filters(stock="low", sort="stock"), language=language)
            .select_related("unit", "preferred_supplier")
            .annotate(on_order=Coalesce(Subquery(coming), ZERO, output_field=listing.QUANTITY))
        )
        return [_candidate(item) for item in found[:LIMIT]]


def _candidate(item: Item) -> Candidate:
    supplier = item.preferred_supplier
    if supplier is not None and supplier.is_archived:
        supplier = None
    return Candidate(item, item.on_order, supplier, suggest(item, item.in_stock, item.on_order))


def suggest(item: Item, in_stock: Decimal, on_order: Decimal) -> Decimal | None:
    if item.reorder_quantity > 0:
        return item.reorder_quantity
    quantity = item.reorder_level * 2 - max(in_stock, ZERO) - on_order
    if quantity <= 0:
        return None
    if not item.unit.allows_decimal:
        quantity = quantity.to_integral_value(rounding=ROUND_CEILING)
    return quantity


@dataclass(frozen=True)
class Choice:
    item: Item
    quantity: Decimal
    supplier: Supplier


@transaction.atomic
def create_drafts(*, business, by, choices: Sequence[Choice], key=None) -> list[PurchaseOrder]:
    """One draft for each supplier, in the order the suppliers first appear. The rate is the
    last one paid, or the usual price; 0 if neither is known (the order's page points it out)."""
    with scope(business=business):
        claim(business, key, by)
        if not choices:
            raise ValidationError(_("Tick at least one item."))
        by_supplier: dict[int, list[Choice]] = {}
        for choice in choices:
            by_supplier.setdefault(choice.supplier.pk, []).append(choice)
        place = Location.objects.for_business(business).get(is_default=True)
        return [
            orders.create_order(
                business=business,
                by=by,
                supplier=chosen[0].supplier,
                deliver_to=place,
                lines=[
                    orders.LineInput(
                        item=choice.item,
                        quantity=choice.quantity,
                        rate=orders.suggested_rate(business, choice.item) or ZERO,
                    )
                    for choice in chosen
                ],
            )
            for chosen in by_supplier.values()
        ]
