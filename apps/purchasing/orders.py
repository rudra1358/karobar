"""Business rules for purchase orders (brief 8.5). Views call these; nothing else
changes an order's lines, totals or status.

Each step locks the order row (`select_for_update()`) and checks its status again
inside the transaction, so two people pressing "Approve" and "Cancel" at the same moment
can't both win: the second one sees the new status and is refused with a plain message.

Words used here:
- place: an order leaves Draft for the first time (sent, or sent for approval). It gets
  its number then, so drafts that are deleted leave no gaps (D-053).
- revision: a change to an order the supplier already has. The old version is kept
  (PurchaseOrderRevision) and the PDF prints "Revision 1", "Revision 2"...
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.idempotency import claim
from apps.businesses.numbering import business_today, financial_year, format_number, take_number
from apps.core.formatting import format_inr
from apps.gst.models import GstRate, format_rate
from apps.gst.tax import line_tax, order_totals, tax_mode
from apps.inventory.models import Item, Location

from . import sharing
from .models import (
    FINISHED_STATUSES,
    SENT_STATUSES,
    OrderStatus,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderRevision,
)

MAX_LINES = 200
ZERO = Decimal("0")


class LineProblem(Exception):
    """Line `index` (from 0, in the order given) can't be saved. Nothing was saved."""

    def __init__(self, index: int, field: str, message: str):
        super().__init__(index, field, message)
        self.index, self.field, self.message = index, field, message


@dataclass
class LineInput:
    """One line as a form gives it. `line`: the existing line it changes, if any."""

    item: Item
    quantity: Decimal
    rate: Decimal
    discount_percent: Decimal = ZERO
    gst_rate: Decimal | None = None  # None: the item's GST rate, or 0
    line: PurchaseOrderLine | None = None


# --- Asking about an order ------------------------------------------------------------------


def needs_approval(order: PurchaseOrder, *, can_approve: bool) -> bool:
    """Must someone else approve this order before it goes to the supplier?"""
    limit = order.business.po_approval_limit
    return limit is not None and order.grand_total >= limit and not can_approve


def suggested_rate(business, item: Item) -> Decimal | None:
    """The rate to fill in for a new line: the last rate this item was ordered at (on a
    placed order), else the item's usual purchase price."""
    with scope(business=business):
        last = (
            PurchaseOrderLine.objects.for_business(business)
            .filter(item=item)
            .exclude(order__status__in=(OrderStatus.DRAFT, OrderStatus.CANCELLED))
            .order_by("-order__order_date", "-id")
            .values_list("rate", flat=True)
            .first()
        )
    return last if last is not None else item.purchase_price


# --- Drafts ---------------------------------------------------------------------------------


@transaction.atomic
def create_order(
    *,
    business,
    by,
    supplier,
    deliver_to: Location,
    lines: Sequence[LineInput],
    expected_date=None,
    notes: str = "",
    terms: str | None = None,
    language: str | None = None,
    key=None,
) -> PurchaseOrder:
    """A new draft. `key`: the form's one-time key (a double tap saves it once)."""
    claim(business, key, by)
    with scope(business=business):
        order = PurchaseOrder(
            business=business,
            created_by=by,
            supplier=supplier,
            deliver_to=deliver_to,
            order_date=business_today(business),
            expected_date=expected_date,
            notes=(notes or "").strip(),
            terms=(business.po_terms if terms is None else terms).strip(),
            language=language or business.default_language,
        )
        _check_parties(business, order, new_supplier=True, new_place=True)
        order.save()
        _save_lines(business, order, lines)
        audit.record(business, by, "order.created", target=order, label=_label(order))
    return order


@transaction.atomic
def change_order(
    *,
    order: PurchaseOrder,
    by,
    lines: Sequence[LineInput],
    can_approve: bool,
    reason: str = "",
    **fields,
) -> PurchaseOrder:
    """Change an order's details and lines.

    - Draft, waiting for approval or approved (not sent yet): changed in place. One that
      was waiting or approved goes back to Draft, so it's approved again if needed.
    - Sent or partly received: saved as a new revision. A line can't go below what has
      been received, nor be removed once something arrived for it. Someone who can't
      approve can't raise the order to the approval limit or above.
    - Received, closed or cancelled: can't be changed.
    """
    allowed = {"supplier", "deliver_to", "expected_date", "notes", "terms", "language"}
    unknown = set(fields) - allowed
    if unknown:
        raise TypeError(f"Not order fields: {sorted(unknown)}")
    business = order.business
    with scope(business=business):
        order = locked(order)
        if order.status in FINISHED_STATUSES:
            raise ValidationError(_("This order is finished and can't be changed."))
        sent = order.status in SENT_STATUSES
        if sent and "supplier" in fields and fields["supplier"] != order.supplier:
            raise ValidationError(
                {
                    "supplier": _(
                        "The supplier already has this order. Cancel it and make a new one."
                    )
                }
            )
        before_total = order.grand_total
        old_snapshot = order.snapshot
        old_supplier, old_place = order.supplier_id, order.deliver_to_id
        for name, value in fields.items():
            setattr(order, name, value.strip() if isinstance(value, str) else value)
        _check_parties(
            business,
            order,
            new_supplier=order.supplier_id != old_supplier,
            new_place=order.deliver_to_id != old_place,
        )
        _save_lines(business, order, lines)
        if sent:
            limit = business.po_approval_limit
            if (
                not can_approve
                and limit is not None
                and order.grand_total >= limit
                and order.grand_total > before_total
            ):
                raise ValidationError(
                    _("Only someone who can approve orders can make this order %(limit)s or more.")
                    % {"limit": format_inr(limit)}
                )
            PurchaseOrderRevision.objects.create(
                business=business,
                created_by=by,
                order=order,
                revision=order.revision,
                reason=(reason or "").strip(),
                snapshot=old_snapshot,
            )
            order.revision += 1
            order.status = status_from_lines(order)
            if order.status == OrderStatus.RECEIVED:
                order.finished_at = timezone.now()
            order.snapshot = snapshot(order)
            sharing.turn_off_all(order)
            action = "order.revised"
        else:
            if order.status in (OrderStatus.PENDING_APPROVAL, OrderStatus.APPROVED):
                order.status = OrderStatus.DRAFT
                order.approved_by, order.approved_at = None, None
            action = "order.changed"
        order.updated_by = by
        order.save()
        changes = {"order_total": [str(before_total), str(order.grand_total)]}
        if sent:
            changes["revision"] = [order.revision - 1, order.revision]
        audit.record(business, by, action, target=order, label=_label(order), changes=changes)
    return order


@transaction.atomic
def delete_draft(*, order: PurchaseOrder, by) -> None:
    """Only a draft that never had a number may be deleted (CLAUDE.md: only drafts)."""
    business = order.business
    with scope(business=business):
        order = locked(order)
        if order.status != OrderStatus.DRAFT or order.number:
            raise ValidationError(
                _("Only a draft that was never sent can be deleted. Cancel this order instead.")
            )
        label = _label(order)
        audit.record(business, by, "order.deleted", label=label)
        order.delete()


# --- Approval and sending -------------------------------------------------------------------


@transaction.atomic
def submit_for_approval(*, order: PurchaseOrder, by) -> PurchaseOrder:
    business = order.business
    with scope(business=business):
        order = locked(order)
        _expect(order, OrderStatus.DRAFT)
        _check_ready(order)
        _number(business, order)
        order.status = OrderStatus.PENDING_APPROVAL
        order.status_reason = ""
        order.updated_by = by
        order.save()
        audit.record(business, by, "order.submitted", target=order, label=_label(order))
    return order


@transaction.atomic
def approve(*, order: PurchaseOrder, by) -> PurchaseOrder:
    """The caller checks `purchasing.po.approve`; the view does."""
    business = order.business
    with scope(business=business):
        order = locked(order)
        _expect(order, OrderStatus.PENDING_APPROVAL)
        order.status = OrderStatus.APPROVED
        order.approved_by, order.approved_at = by, timezone.now()
        order.updated_by = by
        order.save()
        audit.record(business, by, "order.approved", target=order, label=_label(order))
    return order


@transaction.atomic
def send_back(*, order: PurchaseOrder, by, reason: str) -> PurchaseOrder:
    """Not approved: back to Draft, with the reason for the person who made it."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": _("Say what needs to change")})
    business = order.business
    with scope(business=business):
        order = locked(order)
        _expect(order, OrderStatus.PENDING_APPROVAL)
        order.status = OrderStatus.DRAFT
        order.status_reason = reason
        order.updated_by = by
        order.save()
        audit.record(
            business,
            by,
            "order.sent_back",
            target=order,
            label=_label(order),
            changes={"reason": [None, reason]},
        )
    return order


@transaction.atomic
def mark_sent(*, order: PurchaseOrder, by, can_approve: bool) -> PurchaseOrder:
    """The order goes to the supplier (the share or download happens in the browser).
    From Draft when no approval is needed, or from Approved."""
    business = order.business
    with scope(business=business):
        order = locked(order)
        if order.status == OrderStatus.DRAFT:
            _check_ready(order)
            if needs_approval(order, can_approve=can_approve):
                raise ValidationError(
                    _("Orders of %(limit)s or more need approval first. Send it for approval.")
                    % {"limit": format_inr(business.po_approval_limit)}
                )
        else:
            _expect(order, OrderStatus.APPROVED)
        _number(business, order)
        order.status = OrderStatus.SENT
        order.status_reason = ""
        order.sent_at = timezone.now()
        order.snapshot = snapshot(order)
        order.updated_by = by
        order.save()
        audit.record(business, by, "order.sent", target=order, label=_label(order))
    return order


# --- Ending an order --------------------------------------------------------------------------


@transaction.atomic
def cancel(*, order: PurchaseOrder, by, reason: str) -> PurchaseOrder:
    """Only if nothing has been received (brief 8.5). A draft that was never placed is
    deleted instead."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": _("Say why the order is cancelled")})
    business = order.business
    with scope(business=business):
        order = locked(order)
        if order.status in FINISHED_STATUSES:
            raise ValidationError(_("This order is already finished."))
        if not order.number:
            raise ValidationError(_("This draft was never sent. Delete it instead."))
        if any(line.received > 0 for line in order.lines.all()):
            raise ValidationError(
                _(
                    "Some goods on this order were received, so it can't be cancelled. "
                    "Close it short instead."
                )
            )
        order.status = OrderStatus.CANCELLED
        order.status_reason = reason
        order.finished_at = timezone.now()
        order.updated_by = by
        order.save()
        sharing.turn_off_all(order)
        audit.record(
            business,
            by,
            "order.cancelled",
            target=order,
            label=_label(order),
            changes={"reason": [None, reason]},
        )
    return order


@transaction.atomic
def close_short(*, order: PurchaseOrder, by, reason: str) -> PurchaseOrder:
    """Part of the goods came and the rest never will (brief 8.5)."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": _("Say why the rest won't come")})
    business = order.business
    with scope(business=business):
        order = locked(order)
        _expect(order, OrderStatus.PARTLY_RECEIVED)
        order.status = OrderStatus.CLOSED
        order.status_reason = reason
        order.finished_at = timezone.now()
        order.updated_by = by
        order.save()
        sharing.turn_off_all(order)
        audit.record(
            business,
            by,
            "order.closed",
            target=order,
            label=_label(order),
            changes={"reason": [None, reason]},
        )
    return order


# --- Inside ---------------------------------------------------------------------------------


def locked(order: PurchaseOrder) -> PurchaseOrder:
    """The order as it is now, with its row locked until the transaction ends. Only its own
    row (of="self"): locking the business's or supplier's row too would make everyone else
    in the business wait, and two people saving at once could deadlock."""
    return (
        PurchaseOrder.objects.for_business(order.business)
        .select_for_update(of=("self",))
        .select_related("business", "supplier", "deliver_to")
        .get(pk=order.pk)
    )


STATUS_MESSAGES = {  # lazy: translated when shown, in the reader's language
    OrderStatus.DRAFT: gettext_lazy("This order isn't a draft any more."),
    OrderStatus.PENDING_APPROVAL: gettext_lazy("This order isn't waiting for approval any more."),
    OrderStatus.APPROVED: gettext_lazy("This order isn't waiting to be sent any more."),
    OrderStatus.PARTLY_RECEIVED: gettext_lazy("Only a partly received order can be closed short."),
}


def _expect(order: PurchaseOrder, status: str) -> None:
    """Refuse if someone changed the order since the page was opened."""
    if order.status != status:
        raise ValidationError(str(STATUS_MESSAGES[status]))


def _check_ready(order: PurchaseOrder) -> None:
    if not order.lines.exists():
        raise ValidationError(_("Add at least one item to the order."))
    if order.supplier.is_archived:
        raise ValidationError(_("This supplier is archived. Restore them, or choose another."))


def _number(business, order: PurchaseOrder) -> None:
    if order.number:
        return
    year = financial_year(order.order_date, business.financial_year_start_month)
    order.number = format_number(business.po_prefix, year, take_number(business, "po", year))


def _check_parties(business, order: PurchaseOrder, *, new_supplier: bool, new_place: bool):
    supplier, place = order.supplier, order.deliver_to
    if supplier.business_id != business.pk:
        raise ValidationError({"supplier": _("Choose a supplier from the list")})
    if supplier.is_archived and new_supplier:
        raise ValidationError({"supplier": _("This supplier is archived. Choose another.")})
    if place.business_id != business.pk:
        raise ValidationError({"deliver_to": _("Choose a location from the list")})
    if place.is_archived and new_place:
        raise ValidationError({"deliver_to": _("This location is archived. Choose another.")})
    if order.expected_date and order.order_date and order.expected_date < order.order_date:
        raise ValidationError({"expected_date": _("Choose a date on or after the order date")})


def _save_lines(business, order: PurchaseOrder, inputs: Sequence[LineInput]) -> None:
    """Check and work out every line, then write them and the order's totals."""
    if not inputs:
        raise ValidationError(_("Add at least one item to the order."))
    if len(inputs) > MAX_LINES:
        raise ValidationError(
            _("An order can have at most %(count)s lines.") % {"count": MAX_LINES}
        )
    mode = tax_mode(
        business_registered=business.gst_registered,
        supplier_charges_gst=order.supplier.charges_gst,
        supplier_state=order.supplier.state,
        delivery_state=order.deliver_to.delivery_state,
    )
    rates = {money.quantize(Decimal("0.01")): active for money, active in _gst_rates()}
    existing = {line.pk: line for line in order.lines.all()} if order.pk else {}
    kept, worked = set(), []
    for index, given in enumerate(inputs):
        line = given.line
        if line is not None:
            if line.pk not in existing:
                raise LineProblem(index, "item", _("This line isn't on this order."))
            kept.add(line.pk)
        item = given.item
        if item.business_id != business.pk:
            raise LineProblem(index, "item", _("Choose an item from the list"))
        if item.is_archived and (line is None or line.item_id != item.pk):
            raise LineProblem(index, "item", _("This item is archived. Restore it first."))
        if line is not None and line.received > 0 and line.item_id != item.pk:
            raise LineProblem(
                index, "item", _("Goods already came for this line, so its item can't change.")
            )
        quantity = Decimal(given.quantity)
        if quantity <= 0:
            raise LineProblem(index, "quantity", _("Enter a quantity more than 0"))
        if not item.unit.allows_decimal and quantity != quantity.to_integral_value():
            raise LineProblem(
                index,
                "quantity",
                _("%(unit)s are counted in whole numbers. Enter a number like 3.")
                % {"unit": item.unit.label},
            )
        if line is not None and quantity < line.received:
            raise LineProblem(
                index,
                "quantity",
                _("%(received)s already came. Order at least that much.")
                % {"received": f"{line.received.normalize():f} {item.unit.short}"},
            )
        rate = Decimal(given.rate)
        discount = Decimal(given.discount_percent or 0)
        if rate < 0:
            raise LineProblem(index, "rate", _("Enter 0 or more"))
        if not 0 <= discount <= 100:
            raise LineProblem(index, "discount_percent", _("Enter a discount from 0 to 100%"))
        gst = given.gst_rate
        if gst is None:
            gst = item.gst_rate.rate if item.gst_rate_id else ZERO
        gst = Decimal(gst).quantize(Decimal("0.01"))
        was = line.gst_rate if line is not None else None
        if gst not in rates or (not rates[gst] and gst != was):
            raise LineProblem(index, "gst_rate", _("Choose a GST rate from the list"))
        worked.append((given, line, quantity, rate, discount, gst))

    for line_pk, line in existing.items():
        if line_pk not in kept:
            if line.received > 0:
                raise ValidationError(
                    _("Goods already came for %(item)s, so it can't be taken off the order.")
                    % {"item": line.description}
                )
            line.delete()

    if not order.pk:
        order.save()
    taxes = []
    for position, (given, line, quantity, rate, discount, gst) in enumerate(worked, start=1):
        figures = line_tax(
            quantity=quantity, rate=rate, discount_percent=discount, gst_rate=gst, mode=mode
        )
        taxes.append(figures)
        item = given.item
        line = line or PurchaseOrderLine(business=business, order=order)
        line.position = position
        line.item = item
        line.description = item.name
        line.hsn_code = item.hsn_code
        line.unit = item.unit
        line.quantity, line.rate, line.discount_percent = quantity, rate, discount
        line.gst_rate = gst  # what was chosen, even when this order charges no GST
        line.gross, line.discount, line.taxable = figures.gross, figures.discount, figures.taxable
        line.cgst, line.sgst, line.igst = figures.cgst, figures.sgst, figures.igst
        line.total = figures.total
        line.save()
    totals = order_totals(taxes, round_off=business.round_off_totals)
    order.tax_mode = mode
    order.taxable, order.discount = totals.taxable, totals.discount
    order.cgst, order.sgst, order.igst = totals.cgst, totals.sgst, totals.igst
    order.round_off, order.grand_total = totals.round_off, totals.grand_total
    order.save()


def _gst_rates():
    return GstRate.objects.values_list("rate", "is_active")


def status_from_lines(order: PurchaseOrder) -> str:
    """Sent, partly received or received, from what has come so far."""
    lines = list(order.lines.all())
    if lines and all(line.received >= line.quantity for line in lines):
        return OrderStatus.RECEIVED
    if any(line.received > 0 for line in lines):
        return OrderStatus.PARTLY_RECEIVED
    return OrderStatus.SENT


def _label(order: PurchaseOrder) -> str:
    return f"{order.number or _('Draft')} · {order.supplier.name}"


def _address(*parts) -> str:
    return "\n".join(part for part in parts if part)


def snapshot(order: PurchaseOrder) -> dict:
    """The order as the supplier gets it: who, where, what, how much. Saved when it's
    sent, so later edits to the supplier or the business don't change a sent order."""
    business, supplier, place = order.business, order.supplier, order.deliver_to
    return {
        "number": order.number,
        "revision": order.revision,
        "order_date": order.order_date.isoformat(),
        "expected_date": order.expected_date.isoformat() if order.expected_date else None,
        "language": order.language,
        "tax_mode": order.tax_mode,
        "business": {
            "name": business.name,
            "legal_name": business.legal_name,
            "gstin": business.gstin if business.gst_registered else "",
            "address": _address(business.address, f"{business.city} {business.pin_code}".strip()),
            "state": business.state,
            "phone": str(business.phone or ""),
            "email": business.email,
        },
        "supplier": {
            "name": supplier.name,
            "gstin": supplier.gstin,
            "address": _address(supplier.address, f"{supplier.city} {supplier.pin_code}".strip()),
            "state": supplier.state,
            "phone": str(supplier.phone or ""),
        },
        "deliver_to": {
            "name": place.name,
            "address": place.address or business.address,
            "state": place.delivery_state,
        },
        "lines": [
            {
                "item": line.description,
                "local_name": line.item.local_name,
                "hsn": line.hsn_code,
                "quantity": str(line.quantity),
                "unit": line.unit.short,
                "rate": str(line.rate),
                "discount_percent": str(line.discount_percent),
                "gst_rate": format_rate(line.gst_rate),
                "taxable": str(line.taxable),
                "tax": str(line.tax),
                "total": str(line.total),
            }
            for line in order.lines.select_related("unit", "item")
        ],
        "totals": {
            "taxable": str(order.taxable),
            "discount": str(order.discount),
            "cgst": str(order.cgst),
            "sgst": str(order.sgst),
            "igst": str(order.igst),
            "round_off": str(order.round_off),
            "grand_total": str(order.grand_total),
        },
        "notes": order.notes,
        "terms": order.terms,
    }
