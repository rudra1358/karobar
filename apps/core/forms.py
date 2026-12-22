"""A demo form for /styleguide/: shows how every form in the app will look and behave.

A Django Form is a class that lists fields. Given the submitted data (request.POST) it
checks each value (`form.is_valid()`), turns text into Python values (`form.cleaned_data`)
and collects error messages per field. Templates render it with components/field.html.

Error messages follow GOV.UK: say what to do, in plain words ("Enter the quantity"),
not what went wrong in computer terms ("This field is required").
"""

from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _


def number_input(extra_class: str = "") -> forms.TextInput:
    """Text input with a number keypad on phones. type="number" is avoided on purpose:
    it changes values on scroll and rejects "1,250" before our code can read it."""
    return forms.TextInput(
        attrs={"class": f"input num {extra_class}".strip(), "inputmode": "decimal"}
    )


# Gujarati and Devanagari digits (U+0AE6-U+0AEF, U+0966-U+096F) -> 0-9. Phone keyboards
# in those languages type them; people shouldn't have to switch keyboards for a number.
_DIGITS = str.maketrans(
    {**{chr(0x0AE6 + n): str(n) for n in range(10)}, **{chr(0x0966 + n): str(n) for n in range(10)}}
)


class NumberField(forms.DecimalField):
    """A DecimalField that reads numbers the way people type them in India:
    "1,25,000", "₹ 395.50", "૧૨.૫". Commas, spaces and the rupee sign are ignored."""

    def to_python(self, value):
        if isinstance(value, str):
            value = value.translate(_DIGITS)
            value = "".join(value.replace(",", "").replace("₹", "").split())
        return super().to_python(value)


def number_errors(places: int) -> dict:
    """Plain error messages for a NumberField with `places` digits after the point."""
    return {
        "invalid": _("Enter a number, like 12 or 12.5"),
        "min_value": _("Enter 0 or more"),
        "max_value": _("This number is too big"),
        "max_decimal_places": (
            _("Use at most 2 digits after the point, for paise")
            if places == 2
            else _("Use at most 3 digits after the point")
        ),
        "max_digits": _("This number is too big"),
        "max_whole_digits": _("This number is too big"),
    }


def money_field(label, *, required=False, help_text="", **kwargs) -> NumberField:
    """Rupees and paise, 0 or more."""
    return NumberField(
        label=label,
        required=required,
        help_text=help_text,
        max_digits=14,
        decimal_places=2,
        min_value=Decimal(0),
        widget=number_input("input--short"),
        error_messages=number_errors(2),
        **kwargs,
    )


class StyleguideDemoForm(forms.Form):
    supplier = forms.CharField(
        label=_("Supplier"),
        max_length=100,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        error_messages={"required": _("Enter the supplier's name")},
    )
    quantity = forms.DecimalField(
        label=_("Quantity"),
        help_text=_("In bags. You can use decimals, like 12.5"),
        max_digits=14,
        decimal_places=3,
        min_value=Decimal("0.001"),
        widget=number_input("input--short"),
        error_messages={
            "required": _("Enter the quantity"),
            "invalid": _("Quantity must be a number, like 12 or 12.5"),
            "min_value": _("Quantity must be more than 0"),
        },
    )
    rate = forms.DecimalField(
        label=_("Rate per bag"),
        max_digits=14,
        decimal_places=2,
        min_value=Decimal("0"),
        widget=number_input(),
        error_messages={
            "required": _("Enter the rate"),
            "invalid": _("Rate must be an amount in rupees, like 395 or 395.50"),
        },
    )
    notes = forms.CharField(
        label=_("Note for the supplier"),
        required=False,
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 3}),
    )
    share_on_whatsapp = forms.BooleanField(
        label=_("Share the order on WhatsApp after saving"),
        required=False,
        widget=forms.CheckboxInput(),
    )
