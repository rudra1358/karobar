"""All GST arithmetic for purchase orders and receipts lives here (brief 8.5, D-018).

Three questions, answered in this order:

1. **Is there tax at all?** No, when the business isn't GST registered, or when the
   supplier is unregistered or under the composition scheme (they can't charge GST).
2. **Which kind?** It depends on where the supplier is and where the goods go (the
   delivery location, or the business's own state):
   - same state                     -> CGST + SGST, half the rate each
   - same union territory with UTGST -> CGST + UTGST, half each (Chandigarh, Ladakh...)
   - different states               -> IGST, the whole rate
   - "Other Territory" (code 97) on either side -> IGST (D-049; check with a CA)
3. **How much?** Per line: `taxable = quantity x rate - discount`, then each tax part
   is rounded to paise *on that line*, and the order total is the sum of the lines
   (brief 6.6). Rounding per line, not on the total, is what suppliers' invoices do, so
   our estimate matches theirs to the paisa. An optional "Round off" line then rounds the
   grand total to the nearest rupee.

Everything is `Decimal`, rounded half-up (2.345 -> 2.35). Nothing here touches the
database: these are plain functions, easy to test with exact numbers.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _

from .states import get_state

PAISA = Decimal("0.01")
RUPEE = Decimal("1")
ZERO = Decimal("0.00")
OTHER_TERRITORY = "97"


class TaxMode(models.TextChoices):
    SAME_STATE = "cgst_sgst", _("CGST + SGST")
    SAME_UT = "cgst_utgst", _("CGST + UTGST")
    OTHER_STATE = "igst", _("IGST")
    NONE = "none", _("No GST")


def money(value: Decimal) -> Decimal:
    """Round to paise, half-up."""
    if isinstance(value, float):
        raise TypeError("Use Decimal for money, never float.")
    return Decimal(value).quantize(PAISA, rounding=ROUND_HALF_UP)


def tax_mode(
    *,
    business_registered: bool,
    supplier_charges_gst: bool,
    supplier_state: str,
    delivery_state: str,
) -> TaxMode:
    """Which GST applies to an order from this supplier, delivered to this state."""
    if not business_registered or not supplier_charges_gst:
        return TaxMode.NONE
    if not supplier_state or not delivery_state:
        # A registered supplier always has a state (from the GSTIN). Without one we
        # can't tell, so show the whole rate as IGST: the total is the same either way.
        return TaxMode.OTHER_STATE
    if OTHER_TERRITORY in (supplier_state, delivery_state):
        return TaxMode.OTHER_STATE
    if supplier_state != delivery_state:
        return TaxMode.OTHER_STATE
    state = get_state(delivery_state)
    return TaxMode.SAME_UT if state is not None and state.utgst else TaxMode.SAME_STATE


@dataclass(frozen=True)
class LineTax:
    """One order line, worked out."""

    gst_rate: Decimal  # percent, e.g. Decimal("18")
    gross: Decimal  # quantity x rate, in paise
    discount: Decimal  # rupees taken off
    taxable: Decimal  # gross - discount
    cgst: Decimal
    sgst: Decimal  # SGST or UTGST (the "state half")
    igst: Decimal

    @property
    def tax(self) -> Decimal:
        return self.cgst + self.sgst + self.igst

    @property
    def total(self) -> Decimal:
        return self.taxable + self.tax


def line_tax(
    *,
    quantity: Decimal,
    rate: Decimal,
    discount_percent: Decimal = ZERO,
    gst_rate: Decimal,
    mode: TaxMode,
) -> LineTax:
    """Work out one line. Raises ValueError for numbers no form should let through."""
    for name, value in (
        ("quantity", quantity),
        ("rate", rate),
        ("discount_percent", discount_percent),
        ("gst_rate", gst_rate),
    ):
        if isinstance(value, float):
            raise TypeError(f"{name}: use Decimal, never float.")
        if Decimal(value) < 0:
            raise ValueError(f"{name} can't be negative.")
    if Decimal(discount_percent) > 100:
        raise ValueError("discount_percent can't be more than 100.")
    gross = money(Decimal(quantity) * Decimal(rate))
    discount = money(gross * Decimal(discount_percent) / 100)
    taxable = gross - discount
    rate_pct = Decimal(gst_rate) if mode != TaxMode.NONE else Decimal("0")
    cgst = sgst = igst = ZERO
    if mode in (TaxMode.SAME_STATE, TaxMode.SAME_UT):
        # Each half is rounded on its own, so CGST and SGST are always equal.
        cgst = sgst = money(taxable * rate_pct / 200)
    elif mode == TaxMode.OTHER_STATE:
        igst = money(taxable * rate_pct / 100)
    return LineTax(
        gst_rate=rate_pct,
        gross=gross,
        discount=discount,
        taxable=taxable,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
    )


@dataclass(frozen=True)
class RateSummary:
    """One row of the "tax by rate" table on the PDF."""

    gst_rate: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal

    @property
    def tax(self) -> Decimal:
        return self.cgst + self.sgst + self.igst


@dataclass(frozen=True)
class Totals:
    taxable: Decimal
    discount: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    round_off: Decimal  # added to reach the grand total; between -0.50 and +0.50
    grand_total: Decimal
    by_rate: list[RateSummary] = field(default_factory=list)

    @property
    def tax(self) -> Decimal:
        return self.cgst + self.sgst + self.igst


def order_totals(lines: Iterable[LineTax], *, round_off: bool) -> Totals:
    """Add up the lines (already rounded each) and round the grand total if asked."""
    lines = list(lines)
    taxable = sum((line.taxable for line in lines), ZERO)
    discount = sum((line.discount for line in lines), ZERO)
    cgst = sum((line.cgst for line in lines), ZERO)
    sgst = sum((line.sgst for line in lines), ZERO)
    igst = sum((line.igst for line in lines), ZERO)
    exact = taxable + cgst + sgst + igst
    grand_total = exact.quantize(RUPEE, rounding=ROUND_HALF_UP) if round_off else exact
    grand_total = money(grand_total)
    rates: dict[Decimal, list[LineTax]] = {}
    for line in lines:
        rates.setdefault(money(line.gst_rate), []).append(line)
    by_rate = [
        RateSummary(
            gst_rate=rate,
            taxable=sum((line.taxable for line in group), ZERO),
            cgst=sum((line.cgst for line in group), ZERO),
            sgst=sum((line.sgst for line in group), ZERO),
            igst=sum((line.igst for line in group), ZERO),
        )
        for rate, group in sorted(rates.items())
    ]
    return Totals(
        taxable=taxable,
        discount=discount,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        round_off=grand_total - exact,
        grand_total=grand_total,
        by_rate=by_rate,
    )
