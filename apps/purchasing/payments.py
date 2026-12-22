"""Supplier payments, and what is owed (brief 7 and 8.5).

    record_payment()   money went to a supplier, for one order or just "on account"
    undo_payment()     it was typed wrong: it stops counting, and stays in the list
    with_due()         suppliers, each with `due` worked out by the database
    order_money()      one order: its bills, what was paid for it, and its payment status
    ledger()           one supplier's account, line by line, with a running balance

The one formula (brief 7):

    due = opening balance + bill amounts of goods received - payments

Nothing here is stored: `due` is added up each time from rows that never change once saved
(an undone receipt or payment just stops counting). A stored total could drift away from the
rows it came from; a sum can't.

A due below zero is money paid in advance. That is normal, so paying more than is owed is
allowed. A receipt with no bill amount yet can't be counted; pages say so.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, DecimalField, F, OuterRef, Q, Subquery, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.translation import gettext as _
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.idempotency import claim
from apps.businesses.numbering import business_today
from apps.core.formatting import format_inr
from apps.suppliers.models import Supplier

from .models import (
    GoodsReceipt,
    OrderStatus,
    PaymentMode,
    PurchaseOrder,
    SupplierPayment,
)

ZERO = Decimal("0.00")
MONEY = DecimalField(max_digits=16, decimal_places=2)
OLDEST = timedelta(days=365)  # further back is a typing mistake, as for receipts


# --- Recording -------------------------------------------------------------------------------


@transaction.atomic
def record_payment(
    *,
    business,
    by,
    supplier: Supplier,
    amount: Decimal,
    mode: str,
    paid_date: date | None = None,
    order: PurchaseOrder | None = None,
    reference: str = "",
    note: str = "",
    key=None,
) -> SupplierPayment:
    with scope(business=business):
        claim(business, key, by)
        if supplier.business_id != business.pk:
            raise ValidationError(_("Choose a supplier from the list"))
        if isinstance(amount, float):
            raise TypeError("Use Decimal for money, never float.")
        if amount <= 0:
            raise ValidationError({"amount": _("Enter an amount more than 0")})
        if mode not in PaymentMode.values:
            raise ValidationError({"mode": _("Choose how it was paid")})
        if order is not None:
            if order.business_id != business.pk or order.supplier_id != supplier.pk:
                raise ValidationError({"order": _("Choose an order from the list")})
            if not order.number:
                raise ValidationError({"order": _("A draft order can't be paid yet.")})
        today = business_today(business)
        day = paid_date or today
        if day > today:
            raise ValidationError({"paid_date": _("This date is in the future")})
        if day < today - OLDEST:
            raise ValidationError({"paid_date": _("Enter a date in the last 12 months")})
        payment = SupplierPayment.objects.create(
            business=business,
            created_by=by,
            supplier=supplier,
            order=order,
            amount=amount,
            mode=mode,
            paid_date=day,
            reference=(reference or "").strip(),
            note=(note or "").strip(),
        )
        changes = {"payment_mode": [None, mode]}
        if order is not None:
            changes["order_number"] = [None, order.number]
        audit.record(
            business, by, "payment.created", target=payment, label=_label(payment), changes=changes
        )
    return payment


@transaction.atomic
def undo_payment(*, payment: SupplierPayment, by, reason: str) -> SupplierPayment:
    """Payments aren't edited or deleted: a wrong one is undone, and a right one recorded."""
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": _("Say why the payment is undone")})
    business = payment.business
    with scope(business=business):
        payment = (
            SupplierPayment.objects.for_business(business)
            .select_for_update(of=("self",))
            .select_related("supplier")
            .get(pk=payment.pk)
        )
        if payment.is_undone:
            raise ValidationError(_("This payment has already been undone."))
        payment.undone_at, payment.undone_by = timezone.now(), by
        payment.undo_reason = reason
        payment.updated_by = by
        payment.save()
        audit.record(
            business,
            by,
            "payment.undone",
            target=payment,
            label=_label(payment),
            changes={"reason": [None, reason]},
        )
    return payment


def _label(payment: SupplierPayment) -> str:
    return f"{format_inr(payment.amount)} · {payment.supplier.name}"


# --- What is owed ----------------------------------------------------------------------------


def _sum(rows, field: str):
    """A subquery: the sum of `field` over `rows` (which refer to the outer supplier), or 0.
    Two sums as two subqueries, because joining both tables at once would count each bill
    once for every payment."""
    total = rows.order_by().values("supplier").annotate(total=Sum(field)).values("total")
    return Coalesce(Subquery(total), ZERO, output_field=MONEY)


def with_due(suppliers, business):
    """`suppliers` with `billed`, `paid`, `due`, and `no_amount` (receipts not counted)."""
    receipts = GoodsReceipt.objects.for_business(business).filter(
        supplier=OuterRef("pk"), undone_at=None
    )
    paid = SupplierPayment.objects.for_business(business).filter(
        supplier=OuterRef("pk"), undone_at=None
    )
    unknown = (
        receipts.filter(bill_amount=None)
        .order_by()
        .values("supplier")
        .annotate(number=Count("pk"))
        .values("number")
    )
    return suppliers.annotate(
        billed=_sum(receipts, "bill_amount"),
        paid=_sum(paid, "amount"),
        no_amount=Coalesce(Subquery(unknown), 0),
    ).annotate(due=F("opening_balance") + F("billed") - F("paid"))


def supplier_money(supplier: Supplier) -> Supplier:
    """This supplier again, with the figures of `with_due`."""
    business = supplier.business
    with scope(business=business):
        return with_due(Supplier.objects.for_business(business), business).get(pk=supplier.pk)


def totals(business) -> dict:
    """Owed to all suppliers together, and paid in advance to others. Kept apart: money in
    advance with one supplier doesn't pay another."""
    with scope(business=business):
        return with_due(Supplier.objects.for_business(business), business).aggregate(
            owed=Coalesce(Sum("due", filter=Q(due__gt=0)), ZERO, output_field=MONEY),
            advance=Coalesce(-Sum("due", filter=Q(due__lt=0)), ZERO, output_field=MONEY),
        )


# --- One order -------------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderMoney:
    billed: Decimal  # bills of the goods that came
    paid: Decimal  # payments recorded for this order
    no_amount: int  # receipts whose bill amount isn't filled in

    @property
    def due(self) -> Decimal:
        return self.billed - self.paid

    @property
    def status(self) -> str:
        """ "none", "advance", "unpaid", "part" or "paid"; see payment_tag.html."""
        if self.paid > self.billed:
            return "advance"
        if not self.billed:
            return "none"
        if self.due == 0:
            return "paid"
        return "part" if self.paid else "unpaid"


def order_money(order: PurchaseOrder) -> OrderMoney:
    with scope(business=order.business):
        bills = order.receipts.filter(undone_at=None).aggregate(
            total=Sum("bill_amount"), unknown=Count("pk", filter=Q(bill_amount=None))
        )
        paid = order.payments.filter(undone_at=None).aggregate(total=Sum("amount"))["total"]
    return OrderMoney(bills["total"] or ZERO, paid or ZERO, bills["unknown"])


def payable_orders(supplier: Supplier):
    """The orders a payment can be for: numbered ones, newest first. A cancelled order isn't
    offered; money paid for it before still counts for the supplier."""
    return (
        PurchaseOrder.objects.for_business(supplier.business)
        .filter(supplier=supplier)
        .exclude(number="")
        .exclude(status=OrderStatus.CANCELLED)
        .order_by("-order_date", "-pk")
    )


# --- The account, line by line ---------------------------------------------------------------


@dataclass
class Entry:
    day: date | None  # None: the opening balance
    kind: str  # "opening", "receipt" or "payment"
    change: Decimal | None  # raises (+) or lowers (-) what is owed; None: not known yet
    balance: Decimal  # owed after this line
    receipt: GoodsReceipt | None = None
    payment: SupplierPayment | None = None

    @property
    def is_undone(self) -> bool:
        thing = self.receipt or self.payment
        return thing is not None and thing.is_undone


def ledger(supplier: Supplier) -> list[Entry]:
    """Everything between the business and this supplier, newest first. Undone lines are
    listed too, and change nothing."""
    business = supplier.business
    with scope(business=business):
        receipts = list(
            GoodsReceipt.objects.for_business(business)
            .filter(supplier=supplier)
            .select_related("order")
        )
        paid = list(
            SupplierPayment.objects.for_business(business)
            .filter(supplier=supplier)
            .select_related("order")
        )
    rows = [(r.received_date, r.created_at, r, None) for r in receipts]
    rows += [(p.paid_date, p.created_at, None, p) for p in paid]
    rows.sort(key=lambda row: row[:2])
    balance = supplier.opening_balance
    entries = []
    if balance:
        entries.append(Entry(None, "opening", balance, balance))
    for day, _when, receipt, payment in rows:
        change = receipt.bill_amount if receipt is not None else -payment.amount
        thing = receipt or payment
        if change is not None and not thing.is_undone:
            balance += change
        kind = "receipt" if receipt is not None else "payment"
        entries.append(Entry(day, kind, change, balance, receipt, payment))
    return entries[::-1]
