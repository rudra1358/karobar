"""Forms for receiving goods, and the lines of the two receive pages.

A receipt for an order has one box per line of the order ("Came now"), already filled in
with what is still due: when everything came, there is nothing to type. A receipt without an
order has lines that people add themselves, like the order form (forms.py explains the keys).
"""

from dataclasses import dataclass
from decimal import Decimal

from django import forms
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from apps.businesses.idempotency import OnceForm
from apps.businesses.numbering import business_today
from apps.core import uploads
from apps.core.formatting import format_quantity
from apps.core.forms import NumberField, money_field, number_errors, number_input
from apps.inventory import item_list as listing
from apps.inventory.models import Item, Location

from . import editor, orders
from .forms import new_key, row_keys
from .models import PurchaseOrder, PurchaseOrderLine
from .receiving import Details, OrderArrival, WalkInArrival


def _date_field(label, **kwargs) -> forms.DateField:
    return forms.DateField(
        label=label,
        widget=forms.DateInput(attrs={"class": "input input--short", "type": "date"}),
        error_messages={
            "invalid": _("Enter a date, like 31/12/2026"),
            "required": _("Enter the date the goods came"),
        },
        **kwargs,
    )


class BillForm(forms.Form):
    """The supplier's bill or challan. `show_price`: without it there is no amount box, and
    an amount sent anyway is ignored."""

    bill_number = forms.CharField(
        label=_("Bill or challan number"),
        required=False,
        max_length=50,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
    )
    bill_date = _date_field(_("Bill date"), required=False)
    bill_amount = money_field(
        _("Bill amount"),
        help_text=_("With GST. Leave it empty to use the amount worked out from the rates."),
    )
    bill_photo = forms.FileField(
        label=_("Photo of the bill"),
        required=False,
        help_text=_("A photo or a PDF, up to 10 MB."),
        widget=forms.FileInput(attrs={"class": "input input--file", "accept": uploads.ACCEPT}),
        error_messages={"empty": _("The file is empty.")},
    )
    notes = forms.CharField(
        label=_("Note"),
        required=False,
        max_length=1000,
        help_text=_("For example: 2 bags were torn."),
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 2}),
    )

    def __init__(self, *args, show_price: bool, **kwargs):
        super().__init__(*args, **kwargs)
        if not show_price:
            del self.fields["bill_amount"]

    def clean_bill_photo(self) -> uploads.Clean | None:
        photo = self.cleaned_data["bill_photo"]
        return uploads.clean(photo) if photo else None


class ReceiveForm(OnceForm, BillForm):
    location = forms.ModelChoiceField(
        label=_("Where the goods went"),
        queryset=Location.objects.none(),
        to_field_name="public_id",
        empty_label=None,
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={
            "required": _("Choose where the goods went"),
            "invalid_choice": _("Choose a location from the list"),
        },
    )
    received_date = _date_field(_("Date the goods came"))
    over_reason = forms.CharField(
        label=_("Why more came than was ordered"),
        required=False,
        max_length=500,
        help_text=_("Only needed if a quantity is more than what is still due."),
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
    )

    def __init__(self, *args, business, ask_over_reason: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        places = Location.objects.for_business(business).filter(is_archived=False)
        self.fields["location"].queryset = places.order_by("-is_default", "name")
        self.one_place = places.count() == 1
        if not self.is_bound:
            self.initial.setdefault("received_date", business_today(business))
            if self.initial.get("location") is None:
                self.initial["location"] = places.filter(is_default=True).first()
            place = self.initial["location"]
            if isinstance(place, Location):
                self.initial["location"] = place.public_id
        if not ask_over_reason:
            del self.fields["over_reason"]

    def details(self) -> Details:
        data = self.cleaned_data
        return Details(
            received_date=data["received_date"],
            bill_number=data["bill_number"],
            bill_date=data["bill_date"],
            bill_amount=data.get("bill_amount"),
            notes=data["notes"],
        )


def _quantity_field(label, *, required: bool) -> NumberField:
    return NumberField(
        label=label,
        required=required,
        max_digits=14,
        decimal_places=3,
        min_value=Decimal(0) if not required else Decimal("0.001"),
        widget=number_input(),
        error_messages={
            **number_errors(3),
            "required": _("Enter the quantity"),
            "min_value": _("Enter 0 or more")
            if not required
            else _("Enter a quantity more than 0"),
        },
    )


@dataclass
class Row:
    """One line of a receive page: its boxes, the item, and the order's line if any."""

    key: str
    form: forms.Form
    item: Item | None
    line: PurchaseOrderLine | None = None
    last_rate: Decimal | None = None
    error: str = ""

    @property
    def prefix(self) -> str:
        return f"l-{self.key}"

    @property
    def stock_status(self) -> str:
        return listing.status(self.item) if self.item is not None else ""


def all_valid(rows: list[Row]) -> bool:
    return all([row.form.is_valid() and not row.error for row in rows])  # every form checked


# --- For an order ----------------------------------------------------------------------------


class CameForm(forms.Form):
    quantity = _quantity_field(_("Came now"), required=False)

    def clean_quantity(self) -> Decimal:
        return self.cleaned_data["quantity"] or Decimal(0)  # empty: nothing came


def order_rows(order: PurchaseOrder, data=None, *, over_allowed: bool = False) -> list[Row]:
    """The lines something is still due on. A line the page had, but which came in full
    since it was opened, stays: the service then says so next to its box."""
    rows = []
    for line in order.lines.select_related("item__unit", "unit").order_by("position", "pk"):
        prefix = f"l-{line.public_id.hex}"
        sent = data is not None and f"{prefix}-quantity" in data
        if not (line.pending or over_allowed or sent):
            continue
        due = format_quantity(line.pending).replace(",", "") if line.pending else ""
        form = CameForm(data, prefix=prefix, initial={"quantity": due})
        box = form.fields["quantity"]
        box.hide_optional = True  # empty means 0, but it's the box to look at
        box.label = gettext("Came now (%(unit)s)") % {"unit": line.unit.short}
        if not line.unit.allows_decimal:
            box.widget.attrs["inputmode"] = "numeric"
        rows.append(Row(key=line.public_id.hex, form=form, item=line.item, line=line))
    return rows


def order_arrivals(rows: list[Row]) -> list[OrderArrival]:
    return [OrderArrival(row.line, row.form.cleaned_data["quantity"]) for row in rows]


# --- Without an order ------------------------------------------------------------------------


class WalkInLineForm(forms.Form):
    item = forms.UUIDField(widget=forms.HiddenInput)
    quantity = _quantity_field(_("Quantity"), required=True)
    rate = NumberField(
        label=_("Rate"),
        required=False,
        max_digits=14,
        decimal_places=2,
        min_value=Decimal(0),
        widget=number_input(),
        error_messages=number_errors(2),
    )

    def __init__(self, *args, item: Item | None, show_price: bool, **kwargs):
        super().__init__(*args, **kwargs)
        if item is not None:
            unit = item.unit.short
            self.fields["quantity"].label = gettext("Quantity (%(unit)s)") % {"unit": unit}
            self.fields["rate"].label = gettext("Rate (₹ per %(unit)s)") % {"unit": unit}
            if not item.unit.allows_decimal:
                self.fields["quantity"].widget.attrs["inputmode"] = "numeric"
        self.fields["rate"].hide_optional = True  # the page says it may be empty
        if not show_price:
            del self.fields["rate"]


def walk_in_row(business, item: Item, *, show_price: bool) -> Row:
    item = editor._items(business, [str(item.public_id)])[str(item.public_id)]
    last = orders.suggested_rate(business, item) if show_price else None
    key = new_key()
    form = WalkInLineForm(
        prefix=f"l-{key}",
        item=item,
        show_price=show_price,
        initial={"item": item.public_id, "rate": f"{last:.2f}" if last is not None else ""},
    )
    return Row(key=key, form=form, item=item, last_rate=last)


def walk_in_rows(business, data, *, show_price: bool) -> list[Row]:
    keys = row_keys(data)[: orders.MAX_LINES + 1]
    items = editor._items(business, [data.get(f"l-{key}-item", "") for key in keys])
    rows = []
    for key in keys:
        item = items.get(data.get(f"l-{key}-item", ""))
        form = WalkInLineForm(data, prefix=f"l-{key}", item=item, show_price=show_price)
        error = "" if item is not None else gettext("Choose an item from the list")
        rows.append(Row(key=key, form=form, item=item, error=error))
    return rows


def walk_in_arrivals(rows: list[Row]) -> list[WalkInArrival]:
    return [
        WalkInArrival(
            row.item, row.form.cleaned_data["quantity"], row.form.cleaned_data.get("rate")
        )
        for row in rows
    ]


class ReceiptFilterForm(forms.Form):
    q = forms.CharField(
        label=_("Search goods received"),
        required=False,
        max_length=100,
        help_text=_("Receipt number, bill number, order number or supplier"),
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "type": "search",
                "autocomplete": "off",
                "enterkeyhint": "search",
            }
        ),
    )

    def value(self) -> str:
        return self.cleaned_data["q"].strip() if self.is_bound and self.is_valid() else ""
