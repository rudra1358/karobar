"""The stock service: the only code that changes stock (CLAUDE.md, brief 6.2).

Every change, whether a stock in, a stock out, a count correction, a transfer, opening
stock or an undo, goes through `_post()`, which does this in ONE database transaction:

1. Claim the form's one-time key, so a double tap saves once (D-011).
2. Lock the item rows, then the StockLevel rows, always in ID order. Two people
   changing the same item wait for each other instead of both reading "10 in stock"
   and both taking 8. A fixed order means two transactions can never each hold a
   lock the other one wants, which is a deadlock (D-011).
3. Check the rules: quantities in whole numbers for counted units, no stock below
   zero unless the business allows it.
4. Write the movements (the ledger) with the balance after each one, update the
   StockLevel rows and the average cost, and write one Activity log entry.

If anything fails, the whole transaction is rolled back: no half-saved stock.

Average cost (D-039), per item across all locations, for stock coming in at cost c:

    new average = (Q * A + q * c) / (Q + q)

where Q and A are the quantity and average before, and q the quantity coming in. If Q
is zero or less, the old average describes stock that isn't there, so the new average
is simply c. Stock going out leaves the average alone and records it as its cost.
"""

import functools
import time
import uuid
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import reduce
from operator import or_

from django.core.exceptions import ValidationError
from django.db import OperationalError, connection, transaction
from django.db.models import Q, Sum
from django.utils import timezone
from django.utils.translation import gettext as _
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.idempotency import claim
from apps.core.formatting import format_quantity

from .models import Item, Location, MovementKind, StockLevel, StockMovement

CENT = Decimal("0.01")
QUANTITY_STEP = Decimal("0.001")
MAX_QUANTITY = Decimal("99999999999")  # what Decimal(14,3) can hold

IN_KINDS = {MovementKind.OPENING, MovementKind.PURCHASE_RECEIPT, MovementKind.STOCK_IN_OTHER}
OUT_KINDS = {
    MovementKind.STOCK_OUT_USED,
    MovementKind.STOCK_OUT_SOLD,
    MovementKind.DAMAGE_WASTAGE,
    MovementKind.RETURN_TO_SUPPLIER,
    MovementKind.STOCK_OUT_OTHER,
}


class StockChanged(ValidationError):
    """A count was entered against a quantity that has changed since the page loaded."""

    def __init__(self, current: Decimal):
        self.current = current
        super().__init__(
            _("Stock changed while you were counting. Check the new figure and save again."),
            code="stock_changed",
        )


@dataclass(frozen=True)
class Line:
    """One movement to make. `quantity` is signed: positive in, negative out."""

    item: Item
    location: Location
    quantity: Decimal
    kind: str
    unit_cost: Decimal | None = None  # for stock coming in; None: "cost unknown"
    note: str = ""
    reverses: StockMovement | None = None
    reference_type: str = ""
    reference_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Posting:
    """What one action saved."""

    id: uuid.UUID
    movements: list[StockMovement]


# --- Retrying after a deadlock ---------------------------------------------------------


def retry_on_deadlock(function):
    """Run again (up to 3 times) if PostgreSQL ends the transaction as a deadlock victim.

    Locking in ID order makes deadlocks unlikely, but PostgreSQL can still pick a victim
    in rare cases. Retrying is only possible when this call owns the transaction: inside
    someone else's transaction (receiving goods), the error goes up to them; they use
    this decorator themselves.

    Inside someone else's transaction the call still gets its own savepoint, so a refused
    entry leaves nothing behind (not even its claimed form key): the caller can catch
    the error, and the same form can be saved again once it's fixed."""

    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        if connection.in_atomic_block:
            with transaction.atomic():  # a savepoint
                return function(*args, **kwargs)
        for attempt in range(3):
            try:
                with transaction.atomic():
                    return function(*args, **kwargs)
            except OperationalError as error:
                if getattr(error.__cause__, "sqlstate", "") != "40P01" or attempt == 2:
                    raise
                time.sleep(0.05 * (attempt + 1))
        raise AssertionError("unreachable")

    return wrapped


# --- The actions people take -----------------------------------------------------------


@retry_on_deadlock
def stock_in(*, business, by, item, location, quantity, unit_cost=None, note="", key=None):
    """Stock that arrived without a purchase order (brief 8.3, "Stock in")."""
    quantity = _positive(quantity)
    line = Line(item, location, quantity, MovementKind.STOCK_IN_OTHER, _cost(unit_cost), note)
    return _post(business, by, [line], key=key, action="stock.in")


@retry_on_deadlock
def opening_stock(*, business, by, item, location, quantity, unit_cost=None, note="", key=None):
    """What was already on the shelf when the business started using the app."""
    quantity = _positive(quantity)
    line = Line(item, location, quantity, MovementKind.OPENING, _cost(unit_cost), note)
    return _post(business, by, [line], key=key, action="stock.opening")


@retry_on_deadlock
def stock_out(*, business, by, item, location, quantity, reason, note="", key=None):
    """Stock that left: used, sold, damaged, returned to the supplier, or other."""
    if reason not in OUT_KINDS:
        raise ValidationError({"reason": _("Choose why the stock went out")})
    line = Line(item, location, -_positive(quantity), reason, note=note)
    return _post(business, by, [line], key=key, action="stock.out")


@retry_on_deadlock
def correct_count(*, business, by, item, location, counted, expected=None, note="", key=None):
    """Set stock to what was counted. Records the difference as a COUNT_CORRECTION.

    `expected` is the quantity the page showed. If stock changed since then (someone
    recorded a stock out meanwhile), StockChanged is raised instead of saving a
    difference based on an old figure. Returns None when the count already matches."""
    counted = _quantity(counted, field="counted")
    if counted < 0:
        raise ValidationError({"counted": _("A count can't be below zero")})
    # Claim the key first: a double tap must read "already saved", not "stock changed".
    claim(business, key, by)
    with scope(business=business):
        _check_belongs(business, item, location)
        _lock_items([item])
        level = _lock_levels(business, [(item, location)])[(item.pk, location.pk)]
        if expected is not None and level.quantity != Decimal(expected):
            raise StockChanged(level.quantity)
        difference = counted - level.quantity
        if difference == 0:
            return None
        line = Line(item, location, difference, MovementKind.COUNT_CORRECTION, note=note)
        return _post(business, by, [line], key=None, action="stock.count")


@retry_on_deadlock
def transfer(*, business, by, item, from_location, to_location, quantity, note="", key=None):
    """Move stock between two locations: one movement out, one in, same posting."""
    if from_location.pk == to_location.pk:
        raise ValidationError({"to_location": _("Choose a different location to move it to")})
    quantity = _positive(quantity)
    lines = [
        Line(item, from_location, -quantity, MovementKind.TRANSFER_OUT, note=note),
        Line(item, to_location, quantity, MovementKind.TRANSFER_IN, note=note),
    ]
    return _post(business, by, lines, key=key, action="stock.transfer")


@retry_on_deadlock
def undo(*, business, by, movement: StockMovement, note="", key=None):
    """Undo a stock entry with reversing movements (D-040). A transfer is undone whole.

    A movement can be undone once; an undo can't itself be undone (record a new entry
    instead). Goods received are undone from their receipt, not here (undo_goods)."""
    if movement.business_id != business.pk:
        raise ValidationError(_("This entry isn't in this business."))
    with scope(business=business):
        movements = list(
            StockMovement.objects.for_business(business)
            .filter(posting=movement.posting)
            .select_related("item", "location")
            .order_by("id")
        )
        if any(m.kind == MovementKind.REVERSAL for m in movements):
            raise ValidationError(_("An undo can't be undone. Record a new entry instead."))
        if any(m.kind == MovementKind.PURCHASE_RECEIPT for m in movements):
            raise ValidationError(_("Goods received are corrected from the receipt."))
        if StockMovement.objects.for_business(business).filter(reverses__in=movements).exists():
            raise ValidationError(_("This entry has already been undone."))
        lines = [
            Line(
                m.item,
                m.location,
                -m.quantity,
                MovementKind.REVERSAL,
                unit_cost=m.unit_cost,
                note=note,
                reverses=m,
            )
            for m in movements
        ]
        return _post(business, by, lines, key=key, action="stock.undo", allow_archived=True)


# --- Goods received (apps/purchasing/receiving.py) --------------------------------------

GOODS_RECEIPT = "goods_receipt"  # StockMovement.reference_type


@dataclass(frozen=True)
class Arrival:
    item: Item
    quantity: Decimal
    unit_cost: Decimal | None  # before GST; None: cost unknown


@retry_on_deadlock
def goods_in(*, business, by, location, arrivals, reference, note, allow_archived=False):
    """Everything on one goods receipt, as one posting. `reference` is the receipt's public
    ID. No Activity log entry here: the receipt writes its own.

    `allow_archived`: goods on an order may be of an item archived since it was ordered.
    They're standing in the shop, so they are counted."""
    if location.is_archived:
        raise ValidationError({"location": _("This location is archived. Choose another one.")})
    lines = [
        Line(
            each.item,
            location,
            _positive(each.quantity),
            MovementKind.PURCHASE_RECEIPT,
            unit_cost=_cost(each.unit_cost),
            note=note,
            reference_type=GOODS_RECEIPT,
            reference_id=reference,
        )
        for each in arrivals
    ]
    return _post(business, by, lines, key=None, action=None, allow_archived=allow_archived)


@retry_on_deadlock
def undo_goods(*, business, by, reference, note):
    """Take a whole goods receipt back out of stock (Undo receipt). Refused, like any stock
    out, if some of it has already been used and stock may not go below zero."""
    with scope(business=business):
        movements = list(
            StockMovement.objects.for_business(business)
            .filter(
                reference_type=GOODS_RECEIPT,
                reference_id=reference,
                kind=MovementKind.PURCHASE_RECEIPT,
            )
            .select_related("item__unit", "location")
            .order_by("id")
        )
        lines = [
            Line(
                m.item,
                m.location,
                -m.quantity,
                MovementKind.REVERSAL,
                unit_cost=m.unit_cost,
                note=note,
                reverses=m,
                reference_type=GOODS_RECEIPT,
                reference_id=reference,
            )
            for m in movements
        ]
        return _post(business, by, lines, key=None, action=None, allow_archived=True)


# --- The one function that writes stock ------------------------------------------------


def _post(business, by, lines: list[Line], *, key, action, allow_archived=False) -> Posting:
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("_post() must run inside a transaction (use the public functions).")
    claim(business, key, by)
    posting = uuid.uuid4()
    with scope(business=business):
        for line in lines:
            _check_belongs(business, line.item, line.location, allow_archived=allow_archived)
            _check_whole_number(line.item, line.quantity)
        items = _lock_items([line.item for line in lines])
        levels = _lock_levels(business, [(line.item, line.location) for line in lines])
        totals = _totals(business, items)  # per item, across locations, before this posting

        movements = []
        for line in lines:
            item = items[line.item.pk]
            level = levels[(item.pk, line.location.pk)]
            new_balance = level.quantity + line.quantity
            if new_balance < 0 and line.quantity < 0 and not business.allow_negative_stock:
                message = _not_enough(business, item, line.location, level.quantity)
                if len(items) > 1:  # several items at once: say which one
                    message = f"{item.name}: {message}"
                raise ValidationError({"quantity": message})
            unit_cost = _apply_cost(item, totals[item.pk], line)
            totals[item.pk] += line.quantity
            level.quantity = new_balance
            movements.append(
                StockMovement(
                    business=business,
                    item=item,
                    location=line.location,
                    kind=line.kind,
                    quantity=line.quantity,
                    unit_cost=unit_cost,
                    note=line.note[:200],
                    balance_after=new_balance,
                    posting=posting,
                    reverses=line.reverses,
                    reference_type=line.reference_type,
                    reference_id=line.reference_id,
                    created_by=by,
                )
            )
        StockMovement.objects.bulk_create(movements)
        now = timezone.now()
        for level in levels.values():
            level.updated_at = now  # bulk_update doesn't run auto_now
        StockLevel.objects.bulk_update(levels.values(), ["quantity", "updated_at"])
        Item.objects.bulk_update(items.values(), ["average_cost"])
        if action is not None:  # None: the caller writes its own Activity log entry
            _record(business, by, action, lines)
    return Posting(posting, movements)


def _apply_cost(item: Item, total_before: Decimal, line: Line) -> Decimal | None:
    """Update item.average_cost for this line (D-039); return the movement's unit cost.

    Only real value coming in or going back changes the average: stock in, opening
    stock, and undoing either of those or a stock out. Moving stock between locations
    and count corrections are valued at the average and leave it alone."""
    average = item.average_cost
    reversed_kind = line.reverses.kind if line.reverses is not None else None
    changes_value = line.kind in IN_KINDS or reversed_kind in IN_KINDS | OUT_KINDS
    if not changes_value:
        return line.unit_cost if line.kind == MovementKind.REVERSAL else average
    if line.unit_cost is None:
        return None  # cost unknown: the average stays as it is
    remaining = total_before + line.quantity
    if line.quantity > 0:  # coming in, or a stock out put back
        if total_before <= 0:
            item.average_cost = line.unit_cost
        else:
            value = total_before * average + line.quantity * line.unit_cost
            item.average_cost = _money(value / remaining)
    elif remaining > 0:  # undoing an "in": take it back out at its own cost
        value = total_before * average + line.quantity * line.unit_cost
        if value >= 0:
            item.average_cost = _money(value / remaining)
    return line.unit_cost


# --- Locks ------------------------------------------------------------------------------


def _lock_items(items) -> dict[int, Item]:
    """Lock the items' rows in ID order and return fresh copies (current average cost)."""
    ids = sorted({item.pk for item in items})
    locked = Item.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    return {item.pk: item for item in locked}


def _lock_levels(business, pairs) -> dict[tuple[int, int], StockLevel]:
    """Lock the StockLevel rows for these (item, location) pairs, in ID order, creating
    any that don't exist yet. Callers lock the items first (always items, then levels)."""
    keys = sorted({(item.pk, location.pk) for item, location in pairs})
    # A first-ever movement for an item at a location: make its row. If another request
    # makes the same row at the same moment, ignore_conflicts keeps this from failing,
    # and the select_for_update below waits for theirs.
    StockLevel.objects.bulk_create(
        [StockLevel(business=business, item_id=i, location_id=loc) for i, loc in keys],
        ignore_conflicts=True,
    )
    wanted = reduce(or_, (Q(item_id=i, location_id=loc) for i, loc in keys))
    locked = (
        StockLevel.objects.for_business(business)
        .select_for_update()
        .filter(wanted)
        .order_by("item_id", "location_id")
    )
    return {(level.item_id, level.location_id): level for level in locked}


def _totals(business, items: dict[int, Item]) -> dict[int, Decimal]:
    rows = (
        StockLevel.objects.for_business(business)
        .filter(item_id__in=items)
        .values("item_id")
        .annotate(total=Sum("quantity"))
    )
    totals = {item_id: Decimal(0) for item_id in items}
    totals.update({row["item_id"]: row["total"] for row in rows})
    return totals


# --- Checks -----------------------------------------------------------------------------


def _check_belongs(business, item, location, *, allow_archived=False) -> None:
    # The forms only offer this business's items and locations; this is the server-side
    # check, because a browser can send any ID.
    if item.business_id != business.pk or location.business_id != business.pk:
        raise ValidationError(_("Choose an item and a location from this business."))
    if allow_archived:
        return
    if item.is_archived:
        raise ValidationError(_("This item is archived. Restore it before changing its stock."))
    if location.is_archived:
        raise ValidationError(_("This location is archived. Choose another one."))


def _check_whole_number(item: Item, quantity: Decimal) -> None:
    if not item.unit.allows_decimal and quantity != quantity.to_integral_value():
        raise ValidationError(
            {
                "quantity": _("%(unit)s are counted in whole numbers. Enter a number like 3.")
                % {"unit": item.unit.label}
            }
        )


def _quantity(value, *, field="quantity") -> Decimal:
    if isinstance(value, float):
        raise TypeError("Use Decimal for quantities, never float.")
    quantity = Decimal(value)
    if quantity != quantity.quantize(QUANTITY_STEP):
        raise ValidationError({field: _("Use at most 3 digits after the point")})
    if abs(quantity) > MAX_QUANTITY:
        raise ValidationError({field: _("This number is too big")})
    return quantity


def _positive(value) -> Decimal:
    quantity = _quantity(value)
    if quantity <= 0:
        raise ValidationError({"quantity": _("Enter a quantity more than 0")})
    return quantity


def _cost(value) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, float):
        raise TypeError("Use Decimal for money, never float.")
    cost = Decimal(value)
    if cost < 0:
        raise ValidationError({"unit_cost": _("A cost can't be below zero")})
    return _money(cost)


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _not_enough(business, item: Item, location: Location, available: Decimal) -> str:
    amount = f"{format_quantity(max(available, Decimal(0)))} {item.unit.short}"
    if Location.objects.for_business(business).filter(is_archived=False).count() > 1:
        return _(
            "Only %(amount)s in stock at %(location)s. Record a Stock In first, or ask "
            "the owner to allow negative stock in Settings."
        ) % {"amount": amount, "location": location.name}
    return _(
        "Only %(amount)s in stock. Record a Stock In first, or ask the owner to allow "
        "negative stock in Settings."
    ) % {"amount": amount}


# --- Activity log -----------------------------------------------------------------------


def _record(business, by, action: str, lines: list[Line]) -> None:
    """One Activity log entry per posting (D-040): "Recorded stock out: PVC pipe"."""
    first = lines[0]
    changes = {
        "quantity": [None, f"{format_quantity(first.quantity)} {first.item.unit.short}"],
    }
    if action == "stock.transfer":
        changes["location"] = [lines[0].location.name, lines[1].location.name]
    elif Location.objects.for_business(business).filter(is_archived=False).count() > 1:
        changes["location"] = [None, first.location.name]
    audit.record(business, by, action, target=first.item, label=first.item.name, changes=changes)
