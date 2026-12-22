"""The order page's lines and live totals, between the forms and the order service.

Data flow on the order page:

1. GET: `rows_from_order` (editing) or `new_row` (an item chosen) builds one Row per
   line: its LineForm, the item (with stock in hand) and the last rate.
2. While typing, htmx posts the whole form to the totals view every so often.
   `rows_from_post` reads it back and `work_out` runs the same GST arithmetic the
   service will (apps/gst/tax.py), so the totals shown are the totals saved.
3. On "Save draft" or "Send", `line_inputs` turns valid rows into the service's
   LineInput list; the service checks everything again and has the last word.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from apps.gst.models import format_rate
from apps.gst.tax import LineTax, Totals, line_tax, order_totals, tax_mode
from apps.inventory import item_list as listing
from apps.inventory.models import Item

from . import orders
from .forms import LineForm, new_key, row_keys
from .models import PurchaseOrder, PurchaseOrderLine


@dataclass
class Row:
    key: str
    form: LineForm
    item: Item | None
    line: PurchaseOrderLine | None = None
    last_rate: Decimal | None = None
    figures: LineTax | None = None
    error: str = ""

    @property
    def prefix(self) -> str:
        return f"l-{self.key}"

    @property
    def stock_status(self) -> str:
        return listing.status(self.item) if self.item is not None else ""


def _decimal_text(value: Decimal, places: int | None = None) -> str:
    """How a number goes back into a box: "372.00" for money, "12.5" for a quantity."""
    if places is not None:
        return f"{value:.{places}f}"
    return f"{value.normalize():f}"


def _items(business, public_ids) -> dict:
    found = (
        Item.objects.for_business(business)
        .filter(public_id__in=[i for i in public_ids if i])
        .select_related("unit", "gst_rate")
        .annotate(in_stock=listing._stock(business))
    )
    return {str(item.public_id): item for item in found}


def _dress(form: LineForm, item: Item | None) -> LineForm:
    """Labels that say the unit ("Quantity (bag)"), and the right keypad for it."""
    if item is not None:
        unit = item.unit.short
        form.fields["quantity"].label = _("Quantity (%(unit)s)") % {"unit": unit}
        form.fields["rate"].label = _("Rate (₹ per %(unit)s)") % {"unit": unit}
        if not item.unit.allows_decimal:
            form.fields["quantity"].widget.attrs["inputmode"] = "numeric"
    return form


def _gst_text(item: Item) -> str:
    return format_rate(item.gst_rate.rate) if item.gst_rate_id else "0"


def new_row(business, item: Item) -> Row:
    """A fresh line for `item`: the rate filled in from the last order (brief 8.5)."""
    if not hasattr(item, "in_stock"):
        item = _items(business, [str(item.public_id)])[str(item.public_id)]
    last = orders.suggested_rate(business, item)
    key = new_key()
    form = LineForm(
        prefix=f"l-{key}",
        initial={
            "item": item.public_id,
            "rate": _decimal_text(last, 2) if last is not None else "",
            "gst": _gst_text(item),
        },
    )
    return Row(key=key, form=_dress(form, item), item=item, last_rate=last)


def rows_from_order(order: PurchaseOrder) -> list[Row]:
    business = order.business
    lines = list(order.lines.select_related("item").order_by("position", "pk"))
    items = _items(business, [str(line.item.public_id) for line in lines])
    rows = []
    for line in lines:
        key = new_key()
        form = LineForm(
            prefix=f"l-{key}",
            gst_rate=line.gst_rate,
            initial={
                "item": line.item.public_id,
                "line": line.public_id,
                "quantity": _decimal_text(line.quantity),
                "rate": _decimal_text(line.rate, 2),
                "discount": _decimal_text(line.discount_percent) if line.discount_percent else "",
                "gst": format_rate(line.gst_rate),
            },
        )
        item = items[str(line.item.public_id)]
        rows.append(Row(key=key, form=_dress(form, item), item=item, line=line))
    return rows


def rows_from_post(business, data, order: PurchaseOrder | None = None) -> list[Row]:
    """The lines as the page sent them, in order. Unknown items or lines (another
    business's, or made up) get a row error instead of being used."""
    keys = row_keys(data)[: orders.MAX_LINES + 1]
    items = _items(business, [data.get(f"l-{key}-item", "") for key in keys])
    lines = {}
    if order is not None:
        lines = {str(line.public_id): line for line in order.lines.all()}
    rows = []
    for key in keys:
        line = lines.get(data.get(f"l-{key}-line", ""))
        form = LineForm(data, prefix=f"l-{key}", gst_rate=line.gst_rate if line else None)
        item = items.get(data.get(f"l-{key}-item", ""))
        row = Row(key=key, form=_dress(form, item), item=item, line=line)
        if item is None:
            row.error = _("Choose an item from the list")
        elif data.get(f"l-{key}-line") and line is None:
            row.error = _("This line isn't on this order.")
        rows.append(row)
    return rows


def all_valid(rows: list[Row]) -> bool:
    return all([row.form.is_valid() and not row.error for row in rows])  # every form checked


def line_inputs(rows: list[Row]) -> list[orders.LineInput]:
    return [
        orders.LineInput(
            item=row.item,
            quantity=row.form.cleaned_data["quantity"],
            rate=row.form.cleaned_data["rate"],
            discount_percent=row.form.cleaned_data["discount"],
            gst_rate=Decimal(row.form.cleaned_data["gst"]),
            line=row.line,
        )
        for row in rows
    ]


def work_out(business, supplier, deliver_to, rows: list[Row]) -> tuple[str, Totals]:
    """The tax mode and live totals for the rows that are filled in right; sets
    `figures` on each of those rows."""
    mode = tax_mode(
        business_registered=business.gst_registered,
        supplier_charges_gst=supplier.charges_gst if supplier else False,
        supplier_state=supplier.state if supplier else "",
        delivery_state=deliver_to.delivery_state if deliver_to else business.state,
    )
    worked = []
    for row in rows:
        row.figures = None
        data = _values(row)
        if data is None:
            continue
        row.figures = line_tax(
            quantity=data["quantity"],
            rate=data["rate"],
            discount_percent=data["discount"],
            gst_rate=Decimal(data["gst"]),
            mode=mode,
        )
        worked.append(row.figures)
    return mode, order_totals(worked, round_off=business.round_off_totals)


def _values(row: Row) -> dict | None:
    """The line's numbers: as typed (if they are right), or as saved when the page
    has just opened. None if there is nothing to work out yet."""
    if row.item is None:
        return None
    if row.form.is_bound:
        return row.form.cleaned_data if row.form.is_valid() else None
    if row.line is None:
        return None
    return {
        "quantity": row.line.quantity,
        "rate": row.line.rate,
        "discount": row.line.discount_percent,
        "gst": row.line.gst_rate,
    }


def add_problem(rows: list[Row], problem: orders.LineProblem) -> None:
    """Put the service's complaint about one line next to the right box."""
    field = {"quantity": "quantity", "rate": "rate", "discount_percent": "discount"}.get(
        problem.field, "gst" if problem.field == "gst_rate" else None
    )
    row = rows[problem.index]
    if field is None:
        row.error = problem.message
    else:
        row.form.add_error(field, ValidationError(problem.message))
