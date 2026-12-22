"""Forms for purchase orders.

An order page has one OrderForm (supplier, delivery, dates, notes) and one LineForm per
line. Each line's boxes are named with its own short key ("l-3fa9c2d1-quantity"), and
the page sends the keys in order as "row". So a line can be added (htmx brings a new
block) or removed (a small script takes the block away) without renumbering anything:
the server reads whichever keys come back. This is what Django's formsets do, minus
the hidden counter that has to be kept in step.
"""

import re
import secrets
from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Language
from apps.core.forms import NumberField, number_errors, number_input
from apps.gst.models import GstRate, format_rate
from apps.inventory.models import Location

from .models import OrderStatus

KEY = re.compile(r"^[0-9a-f]{8}$")


def new_key() -> str:
    return secrets.token_hex(4)


def row_keys(data) -> list[str]:
    """The line keys the page sent, in order; anything else is ignored."""
    keys = []
    for key in data.getlist("row"):
        if KEY.match(key) and key not in keys:
            keys.append(key)
    return keys


def gst_choices(also: Decimal | None = None) -> list[tuple[str, str]]:
    """GST rates in use now, plus `also` (the rate a line already has, even if it is
    no longer in use, so an old line can keep it)."""
    rates = {
        rate.quantize(Decimal("0.01"))
        for rate in GstRate.objects.active().values_list("rate", flat=True)
    }
    if also is not None:
        rates.add(Decimal(also).quantize(Decimal("0.01")))
    return [(format_rate(rate), f"{format_rate(rate)}%") for rate in sorted(rates)]


class OrderForm(forms.Form):
    supplier = forms.UUIDField(widget=forms.HiddenInput)
    deliver_to = forms.ModelChoiceField(
        label=_("Deliver to"),
        queryset=Location.objects.none(),
        to_field_name="public_id",
        empty_label=None,
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={
            "required": _("Choose where the goods should go"),
            "invalid_choice": _("Choose a location from the list"),
        },
    )
    expected_date = forms.DateField(
        label=_("Expected by"),
        required=False,
        widget=forms.DateInput(attrs={"class": "input input--short", "type": "date"}),
        error_messages={"invalid": _("Enter a date, like 31/12/2026")},
    )
    notes = forms.CharField(
        label=_("Note for the supplier"),
        required=False,
        max_length=1000,
        help_text=_("Printed on the order."),
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 2}),
    )
    terms = forms.CharField(
        label=_("Terms"),
        required=False,
        max_length=2000,
        help_text=_("Printed at the end of the order. The usual terms come from Settings."),
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 3}),
    )
    language = forms.ChoiceField(
        label=_("Language of the order"),
        choices=Language.choices,
        help_text=_("The language the supplier reads the order in."),
        widget=forms.Select(attrs={"class": "select"}),
    )
    reason = forms.CharField(
        label=_("What changed, for the record"),
        required=False,
        max_length=500,
        help_text=_("The supplier already has this order. Saving makes a new revision."),
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
    )

    def __init__(self, *args, business, order=None, **kwargs):
        super().__init__(*args, **kwargs)
        places = Location.objects.for_business(business).filter(is_archived=False)
        if order is not None and order.deliver_to.is_archived:
            places = Location.objects.for_business(business).filter(
                pk__in=[*places.values_list("pk", flat=True), order.deliver_to_id]
            )
        self.fields["deliver_to"].queryset = places.order_by("-is_default", "name")
        if order is None or order.status not in (OrderStatus.SENT, OrderStatus.PARTLY_RECEIVED):
            del self.fields["reason"]


class LineForm(forms.Form):
    item = forms.UUIDField(widget=forms.HiddenInput)
    line = forms.UUIDField(widget=forms.HiddenInput, required=False)
    quantity = NumberField(
        label=_("Quantity"),
        max_digits=14,
        decimal_places=3,
        min_value=Decimal("0.001"),
        widget=number_input(),
        error_messages={
            **number_errors(3),
            "required": _("Enter the quantity"),
            "min_value": _("Enter a quantity more than 0"),
        },
    )
    rate = NumberField(
        label=_("Rate"),
        max_digits=14,
        decimal_places=2,
        min_value=Decimal(0),
        widget=number_input(),
        error_messages={**number_errors(2), "required": _("Enter the rate")},
    )
    discount = NumberField(
        label=_("Discount %"),
        required=False,
        max_digits=5,
        decimal_places=2,
        min_value=Decimal(0),
        max_value=Decimal(100),
        widget=number_input(),
        error_messages={
            **number_errors(2),
            "max_value": _("Enter a discount from 0 to 100%"),
        },
    )
    gst = forms.ChoiceField(
        label=_("GST"),
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={"invalid_choice": _("Choose a GST rate from the list")},
    )

    def __init__(self, *args, gst_rate=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["gst"].choices = gst_choices(gst_rate)

    def clean_discount(self):
        return self.cleaned_data["discount"] or Decimal(0)


class FilterForm(forms.Form):
    SHOW = (
        ("", _("Open orders")),
        ("approval", _("Waiting for approval")),
        ("due", _("Deliveries due")),
        ("draft", _("Drafts")),
        ("finished", _("Finished")),
        ("all", _("All orders")),
    )
    q = forms.CharField(
        label=_("Search orders"),
        required=False,
        max_length=100,
        help_text=_("Order number or supplier"),
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "type": "search",
                "autocomplete": "off",
                "enterkeyhint": "search",
            }
        ),
    )
    show = forms.ChoiceField(
        label=_("Show"),
        required=False,
        choices=SHOW,
        widget=forms.Select(attrs={"class": "select"}),
    )

    def values(self) -> tuple[str, str]:
        if not self.is_bound or not self.is_valid():
            return "", ""
        return self.cleaned_data["q"].strip(), self.cleaned_data["show"]


class ReasonForm(forms.Form):
    reason = forms.CharField(
        label=_("Reason"),
        max_length=500,
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 3}),
    )

    def __init__(self, *args, label=None, help_text="", required_message=None, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["reason"]
        if label:
            field.label = label
        field.help_text = help_text
        field.error_messages["required"] = required_message or _("Enter a reason")
