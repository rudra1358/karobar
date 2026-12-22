"""Receiving goods into stock (brief 8.5), with or without a purchase order.

    receive_order()    goods for an order came: all of it, or a part
    receive_walk_in()  goods bought without an order
    change_bill()      the supplier's bill came later, or its details were typed wrong
    undo_receipt()     the receipt was wrong: take the goods back out of stock

What one receipt does, all in ONE database transaction (nothing is ever half saved):

1. Claim the form's one-time key: a double tap saves once (D-011).
2. Lock the order's row. Two people receiving the last 5 bags at the same moment take
   turns; the second one sees that nothing is due any more.
3. Check each line against what is still due.
4. Take the next receipt number and save the receipt.
5. Hand the goods to the stock service: movements, balances and the average cost.
6. Save the receipt's lines, raise "received" on the order's lines, and set the order's
   status.

Everyone locks in the same order (order, receipt, number, items, stock levels), so two
transactions can't each hold a lock the other one wants. The receipt's lines are saved
after the stock service has locked the items: saving a row that points to an item also
takes a light lock on it.

What the goods cost (D-057). The rate, less the line's discount, before GST, goes into the
item's average cost. The bill amount is what is owed: worked out with GST, by the same
arithmetic as the order, unless someone types what the bill says. Without a rate (staff
don't see prices, so a walk-in receipt of theirs has none) the cost is unknown: the average
stays as it is and the amount is empty until someone fills it in.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.idempotency import claim
from apps.businesses.numbering import (
    business_today,
    financial_year,
    format_number,
    take_number,
)
from apps.core import uploads
from apps.core.formatting import format_quantity
from apps.gst.tax import line_tax, order_totals, tax_mode
from apps.inventory import stock
from apps.inventory.models import Item

from .models import (
    SENT_STATUSES,
    GoodsReceipt,
    GoodsReceiptLine,
    OrderStatus,
    PurchaseOrder,
    PurchaseOrderLine,
)
from .orders import MAX_LINES, LineProblem, locked, status_from_lines

ZERO = Decimal("0")
CENT = Decimal("0.01")
FOLDER = "receipts"  # in the private storage
# A date further back than this is a typing mistake, and would count in an old year.
OLDEST = timedelta(days=365)
UNSEEN = object()  # change_bill: "this person can't see the amount, so leave it"


@dataclass(frozen=True)
class OrderArrival:
    """How much came now for one line of the order."""

    line: PurchaseOrderLine
    quantity: Decimal


@dataclass(frozen=True)
class WalkInArrival:
    item: Item
    quantity: Decimal
    rate: Decimal | None = None  # before GST; None: not known


@dataclass(frozen=True)
class Details:
    """The parts of the form both kinds of receipt share."""

    received_date: date | None = None  # None: today
    bill_number: str = ""
    bill_date: date | None = None
    bill_amount: Decimal | None = None  # None: use the worked-out amount
    notes: str = ""


@dataclass(frozen=True)
class _Worked:
    """One line, checked and worked out."""

    item: Item
    description: str
    quantity: Decimal
    unit_cost: Decimal | None
    total: Decimal | None
    order_line: PurchaseOrderLine | None = None


# --- For an order ----------------------------------------------------------------------------


def receive_order(*, order: PurchaseOrder, photo: uploads.Clean | None = None, **rest):
    """`photo`: the bill, from uploads.clean(). See _receive_order for the rest."""
    with uploads.stored(photo, order.business, FOLDER) as name:
        return _receive_order(order=order, bill_file=name, **rest)


@stock.retry_on_deadlock
def _receive_order(
    *,
    order: PurchaseOrder,
    by,
    location,
    arrivals: Sequence[OrderArrival],
    details: Details | None = None,
    over_reason: str = "",
    bill_file: str = "",
    key=None,
) -> GoodsReceipt:
    details = details or Details()
    over_reason = (over_reason or "").strip()
    business = order.business
    with scope(business=business):
        claim(business, key, by)
        order = locked(order)
        business = order.business  # as it is now, with its settings
        if order.status not in SENT_STATUSES:
            raise ValidationError(_("This order isn't waiting for goods any more."))
        lines = {line.pk: line for line in order.lines.select_related("item__unit")}
        worked, taxes, more_came = [], [], False
        for index, arrival in enumerate(arrivals):
            quantity = Decimal(arrival.quantity)
            if quantity == 0:
                continue  # nothing came for this line
            line = lines.pop(arrival.line.pk, None)
            if line is None:
                raise LineProblem(
                    index, "quantity", _("The order was changed: this line isn't on it any more.")
                )
            _check_quantity(index, line.item, quantity)
            if line.unit_id != line.item.unit_id:
                raise LineProblem(
                    index,
                    "quantity",
                    _("This item's unit was changed after it was ordered. Change it back first."),
                )
            if quantity > line.pending:
                if not business.allow_over_receiving:
                    raise LineProblem(index, "quantity", _only_due(line))
                more_came = True
            figures = line_tax(
                quantity=quantity,
                rate=line.rate,
                discount_percent=line.discount_percent,
                gst_rate=line.gst_rate,
                mode=order.tax_mode,
            )
            taxes.append(figures)
            worked.append(
                _Worked(
                    item=line.item,
                    description=line.description,
                    quantity=quantity,
                    unit_cost=_unit_cost(figures.taxable, quantity),
                    total=figures.total,
                    order_line=line,
                )
            )
        if not worked:
            raise ValidationError(_("Enter how much came for at least one item."))
        if more_came and not over_reason:
            raise ValidationError({"over_reason": _("Say why more came than was ordered")})

        receipt = GoodsReceipt(
            order=order, supplier=order.supplier, over_reason=over_reason if more_came else ""
        )
        _save(business, by, receipt, location, worked, taxes, details, bill_file)
        for each in worked:
            each.order_line.received += each.quantity
            each.order_line.save(update_fields=["received", "updated_at"])
        order.status = status_from_lines(order)
        if order.status == OrderStatus.RECEIVED:
            order.finished_at = timezone.now()
        order.updated_by = by
        order.save(update_fields=["status", "finished_at", "updated_by", "updated_at"])
        _record_created(business, by, receipt, worked)
    return receipt


def _only_due(line: PurchaseOrderLine) -> str:
    if not line.pending:
        return _("All of this item has already come.")
    amount = f"{format_quantity(line.pending)} {line.item.unit.short}"
    return _("Only %(amount)s still due on this order.") % {"amount": amount}


# --- Without an order ------------------------------------------------------------------------


def receive_walk_in(*, business, photo: uploads.Clean | None = None, **rest) -> GoodsReceipt:
    with uploads.stored(photo, business, FOLDER) as name:
        return _receive_walk_in(business=business, bill_file=name, **rest)


@stock.retry_on_deadlock
def _receive_walk_in(
    *,
    business,
    by,
    supplier,
    location,
    arrivals: Sequence[WalkInArrival],
    details: Details | None = None,
    bill_file: str = "",
    key=None,
) -> GoodsReceipt:
    details = details or Details()
    with scope(business=business):
        claim(business, key, by)
        if supplier.business_id != business.pk:
            raise ValidationError(_("Choose a supplier from the list"))
        if supplier.is_archived:
            raise ValidationError(_("This supplier is archived. Choose another."))
        if not arrivals:
            raise ValidationError(_("Add at least one item."))
        if len(arrivals) > MAX_LINES:
            raise ValidationError(
                _("A receipt can have at most %(count)s lines.") % {"count": MAX_LINES}
            )
        mode = tax_mode(
            business_registered=business.gst_registered,
            supplier_charges_gst=supplier.charges_gst,
            supplier_state=supplier.state,
            delivery_state=location.delivery_state,
        )
        worked, taxes = [], []
        for index, arrival in enumerate(arrivals):
            item, quantity = arrival.item, Decimal(arrival.quantity)
            if item.business_id != business.pk:
                raise LineProblem(index, "item", _("Choose an item from the list"))
            if item.is_archived:
                raise LineProblem(index, "item", _("This item is archived. Restore it first."))
            _check_quantity(index, item, quantity)
            figures = None
            if arrival.rate is not None:
                if arrival.rate < 0:
                    raise LineProblem(index, "rate", _("Enter 0 or more"))
                figures = line_tax(
                    quantity=quantity,
                    rate=arrival.rate,
                    gst_rate=item.gst_rate.rate if item.gst_rate_id else ZERO,
                    mode=mode,
                )
            taxes.append(figures)
            worked.append(
                _Worked(
                    item=item,
                    description=item.name,
                    quantity=quantity,
                    unit_cost=arrival.rate,
                    total=figures.total if figures else None,
                )
            )
        receipt = GoodsReceipt(supplier=supplier)
        _save(business, by, receipt, location, worked, taxes, details, bill_file)
        _record_created(business, by, receipt, worked)
    return receipt


# --- The bill, afterwards --------------------------------------------------------------------


def change_bill(
    *,
    receipt: GoodsReceipt,
    by,
    bill_number: str,
    bill_date: date | None,
    notes: str,
    bill_amount=UNSEEN,
    photo: uploads.Clean | None = None,
) -> GoodsReceipt:
    """Bill details only; what came is changed by undoing the receipt. An empty amount goes
    back to the worked-out one. A new photo takes the place of the old one."""
    business = receipt.business
    with (
        uploads.stored(photo, business, FOLDER) as name,
        transaction.atomic(),
        scope(business=business),
    ):
        receipt = _locked_receipt(receipt)
        if receipt.is_undone:
            raise ValidationError(_("This receipt was undone, so it can't be changed."))
        _check_bill_date(business, bill_date)
        fields = ("bill_number", "bill_date", "bill_amount")
        before = {field: getattr(receipt, field) for field in fields}
        receipt.bill_number = (bill_number or "").strip()
        receipt.bill_date = bill_date
        receipt.notes = (notes or "").strip()
        if bill_amount is not UNSEEN:
            receipt.bill_amount = receipt.worked_out if bill_amount is None else bill_amount
        changes = {
            field: [_text(before[field]), _text(getattr(receipt, field))]
            for field in fields
            if before[field] != getattr(receipt, field)
        }
        if name:
            old_file = receipt.bill_file.name
            receipt.bill_file = name
            changes["bill_photo"] = [None, True]
            if old_file:  # only once the change is really saved
                storage = uploads.private_storage()
                transaction.on_commit(lambda: storage.delete(old_file))
        receipt.updated_by = by
        receipt.save()
        audit.record(
            business,
            by,
            "receipt.bill_changed",
            target=receipt,
            label=_label(receipt),
            changes=changes,
        )
    return receipt


# --- Undo ------------------------------------------------------------------------------------


@stock.retry_on_deadlock
def undo_receipt(*, receipt: GoodsReceipt, by, reason: str) -> GoodsReceipt:
    """Take the whole receipt back: cancelling stock entries (D-040), and the order's lines
    are due again. An order that was fully received or closed short is open again."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": _("Say why the receipt is undone")})
    business = receipt.business
    with scope(business=business):
        order = locked(receipt.order) if receipt.order_id else None
        receipt = _locked_receipt(receipt)
        if receipt.is_undone:
            raise ValidationError(_("This receipt has already been undone."))
        stock.undo_goods(
            business=business,
            by=by,
            reference=receipt.public_id,
            note=f"{receipt.number}: {reason}",
        )
        if order is not None:
            for line in receipt.lines.select_related("order_line"):
                line.order_line.received -= line.quantity
                line.order_line.save(update_fields=["received", "updated_at"])
            order.status = status_from_lines(order)
            order.status_reason = ""
            if order.status != OrderStatus.RECEIVED:
                order.finished_at = None
            order.updated_by = by
            order.save()
        receipt.undone_at, receipt.undone_by = timezone.now(), by
        receipt.undo_reason = reason
        receipt.updated_by = by
        receipt.save()
        audit.record(
            business,
            by,
            "receipt.undone",
            target=receipt,
            label=_label(receipt),
            changes={"reason": [None, reason]},
        )
    return receipt


def same_bill(receipt: GoodsReceipt) -> GoodsReceipt | None:
    """Another receipt from this supplier with the same bill number. Often a mistake (the
    goods were entered twice), but one bill can also cover two deliveries: so a warning."""
    if not receipt.bill_number:
        return None
    with scope(business=receipt.business):
        return (
            GoodsReceipt.objects.for_business(receipt.business)
            .filter(
                supplier=receipt.supplier_id,
                bill_number__iexact=receipt.bill_number,
                undone_at=None,
            )
            .exclude(pk=receipt.pk)
            .first()
        )


# --- Inside ----------------------------------------------------------------------------------


def _save(business, by, receipt, location, worked, taxes, details: Details, bill_file) -> None:
    """Steps 4 to 6 of the list at the top, for both kinds of receipt."""
    if location.business_id != business.pk:
        raise ValidationError({"location": _("Choose a location from the list")})
    today = business_today(business)
    day = details.received_date or today
    if day > today:
        raise ValidationError({"received_date": _("This date is in the future")})
    if day < today - OLDEST:
        raise ValidationError({"received_date": _("Enter a date in the last 12 months")})
    _check_bill_date(business, details.bill_date)
    known = all(figures is not None for figures in taxes)
    receipt.worked_out = (
        order_totals(taxes, round_off=business.round_off_totals).grand_total if known else None
    )
    receipt.bill_amount = receipt.worked_out if details.bill_amount is None else details.bill_amount
    receipt.business = business
    receipt.location = location
    receipt.received_date = day
    receipt.bill_number = (details.bill_number or "").strip()
    receipt.bill_date = details.bill_date
    receipt.notes = (details.notes or "").strip()
    receipt.bill_file = bill_file
    receipt.created_by = by
    year = financial_year(day, business.financial_year_start_month)
    receipt.number = format_number(business.grn_prefix, year, take_number(business, "grn", year))
    receipt.save()
    stock.goods_in(
        business=business,
        by=by,
        location=location,
        arrivals=[stock.Arrival(each.item, each.quantity, each.unit_cost) for each in worked],
        reference=receipt.public_id,
        note=receipt.number,
        allow_archived=receipt.order_id is not None,
    )
    GoodsReceiptLine.objects.bulk_create(
        GoodsReceiptLine(
            business=business,
            created_by=by,
            receipt=receipt,
            order_line=each.order_line,
            item=each.item,
            description=each.description,
            unit=each.item.unit,
            quantity=each.quantity,
            unit_cost=each.unit_cost,
            total=each.total,
        )
        for each in worked
    )


def _record_created(business, by, receipt, worked) -> None:
    changes = {"lines": [None, len(worked)]}
    if len(worked) == 1:
        amount = f"{format_quantity(worked[0].quantity)} {worked[0].item.unit.short}"
        changes = {"quantity": [None, f"{worked[0].description}, {amount}"]}
    if receipt.order_id:
        changes["order_number"] = [None, receipt.order.number]
    if receipt.over_reason:
        changes["over_reason"] = [None, receipt.over_reason]
    audit.record(
        business, by, "receipt.created", target=receipt, label=_label(receipt), changes=changes
    )


def _check_quantity(index: int, item: Item, quantity: Decimal) -> None:
    if quantity <= 0:
        raise LineProblem(index, "quantity", _("Enter a quantity more than 0"))
    if not item.unit.allows_decimal and quantity != quantity.to_integral_value():
        raise LineProblem(
            index,
            "quantity",
            _("%(unit)s are counted in whole numbers. Enter a number like 3.")
            % {"unit": item.unit.label},
        )


def _check_bill_date(business, day: date | None) -> None:
    if day is not None and day > business_today(business):
        raise ValidationError({"bill_date": _("This date is in the future")})


def _unit_cost(taxable: Decimal, quantity: Decimal) -> Decimal:
    return (taxable / quantity).quantize(CENT, rounding=ROUND_HALF_UP)


def _text(value) -> str:
    return "" if value is None else str(value)


def _locked_receipt(receipt: GoodsReceipt) -> GoodsReceipt:
    return (
        GoodsReceipt.objects.for_business(receipt.business)
        .select_for_update(of=("self",))
        .select_related("supplier", "location")
        .get(pk=receipt.pk)
    )


def _label(receipt: GoodsReceipt) -> str:
    return f"{receipt.number} · {receipt.supplier.name}"
