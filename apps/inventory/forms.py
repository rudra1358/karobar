"""Forms for item and stock pages. They check what was typed; the services check the
business rules (apps/inventory/items.py, stock.py, catalogue.py)."""

from django import forms
from django.utils.translation import gettext_lazy as _
from django_scopes import scope

from .models import Category


class UnitForm(forms.Form):
    name = forms.CharField(
        label=_("Unit name"),
        max_length=40,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        help_text=_("For example: Tin, Carton, Sheet."),
        error_messages={"required": _("Enter a name for the unit")},
    )
    symbol = forms.CharField(
        label=_("Short name"),
        max_length=12,
        required=False,
        widget=forms.TextInput(attrs={"class": "input input--short", "autocomplete": "off"}),
        help_text=_("Shown after quantities, like “10 tin”. Leave empty to use the name."),
    )
    allows_decimal = forms.BooleanField(
        label=_("Allow part quantities, like 2.5"),
        required=False,
        help_text=_("Tick for things weighed or measured. Leave empty for things counted."),
    )


class CategoryForm(forms.Form):
    name = forms.CharField(
        label=_("Category name"),
        max_length=60,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        help_text=_("For example: Pipes, Cement, Electrical."),
        error_messages={"required": _("Enter a name for the category")},
    )
    parent = forms.ModelChoiceField(
        label=_("Inside another category"),
        queryset=Category.objects.none(),
        required=False,
        empty_label=_("No, at the top"),
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={"invalid_choice": _("Choose a category from the list")},
    )

    def __init__(self, *args, business, category=None, **kwargs):
        super().__init__(*args, **kwargs)
        with scope(business=business):
            tops = Category.objects.for_business(business).filter(
                parent__isnull=True, is_archived=False
            )
            if category is not None:
                tops = tops.exclude(pk=category.pk)
            self.fields["parent"].queryset = tops.order_by("name")
            if category is not None and category.children.exists():
                del self.fields["parent"]  # it has categories inside it: it stays at the top


class LocationForm(forms.Form):
    name = forms.CharField(
        label=_("Location name"),
        max_length=80,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        help_text=_("For example: Shop, Godown, Branch on MG Road."),
        error_messages={"required": _("Enter a name for the location")},
    )
    address = forms.CharField(
        label=_("Address"),
        required=False,
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 3}),
        help_text=_("Goes on purchase orders delivered here."),
    )


class StockRulesForm(forms.Form):
    allow_negative_stock = forms.BooleanField(
        label=_("Allow stock to go below zero"),
        required=False,
        help_text=_(
            "Leave this off unless you sell before you record stock coming in. When it's "
            "off, nobody can record more going out than the app shows in stock."
        ),
    )
