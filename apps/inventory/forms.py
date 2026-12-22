"""Forms for item and stock pages. They check what was typed; the services check the
business rules (apps/inventory/items.py, stock.py, catalogue.py)."""

from decimal import Decimal

from django import forms
from django.db.models import Case, F, Value, When
from django.db.models.functions import Coalesce
from django.utils.translation import gettext_lazy as _
from django_scopes import scope

from apps.businesses.idempotency import OnceForm
from apps.core.forms import NumberField, number_input
from apps.gst.models import GstRate

from .item_list import Filters
from .models import Category, Location, Unit
from .units import SYSTEM_UNITS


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


# --- Items ------------------------------------------------------------------------------


def _number_errors(places: int) -> dict:
    return {
        "invalid": _("Enter a number, like 12 or 12.5"),
        "min_value": _("Enter 0 or more"),
        "max_decimal_places": (
            _("Use at most 2 digits after the point, for paise")
            if places == 2
            else _("Use at most 3 digits after the point")
        ),
        "max_digits": _("This number is too big"),
        "max_whole_digits": _("This number is too big"),
    }


def _quantity_field(label, help_text, **kwargs) -> NumberField:
    return NumberField(
        label=label,
        help_text=help_text,
        required=False,
        max_digits=14,
        decimal_places=3,
        min_value=Decimal(0),
        widget=number_input("input--short"),
        error_messages=_number_errors(3),
        **kwargs,
    )


class UnitChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj: Unit) -> str:
        return obj.label if obj.short == obj.label else f"{obj.label} ({obj.short})"


class ItemForm(forms.Form):
    """Add or change an item. Without the price permission there is no price box at
    all, so the price can't be seen or changed (D-038)."""

    name = forms.CharField(
        label=_("Item name"),
        max_length=120,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        help_text=_("As you say it at the counter, like “PVC pipe 1 inch”."),
        error_messages={"required": _("Enter the item's name")},
    )
    local_name = forms.CharField(
        label=_("Name in Gujarati or Hindi"),
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        help_text=_("Search finds the item by either name."),
    )
    unit = UnitChoiceField(
        label=_("Unit"),
        queryset=Unit.objects.none(),
        to_field_name="public_id",
        empty_label=_("Choose a unit"),
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={
            "required": _("Choose a unit"),
            "invalid_choice": _("Choose a unit from the list"),
        },
    )
    category = forms.ModelChoiceField(
        label=_("Category"),
        queryset=Category.objects.none(),
        to_field_name="public_id",
        required=False,
        empty_label=_("No category"),
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={"invalid_choice": _("Choose a category from the list")},
    )
    code = forms.CharField(
        label=_("Item code"),
        max_length=30,
        required=False,
        widget=forms.TextInput(attrs={"class": "input input--short", "autocomplete": "off"}),
        help_text=_("Leave empty and we'll make one, like ITEM-0012."),
    )
    purchase_price = NumberField(
        label=_("Usual purchase price (₹)"),
        required=False,
        max_digits=14,
        decimal_places=2,
        min_value=Decimal(0),
        widget=number_input("input--short"),
        help_text=_("Per unit, before GST. Used to fill in new purchase orders."),
        error_messages=_number_errors(2),
    )
    reorder_level = _quantity_field(
        _("Reorder level"),
        _("When stock falls to this or below, the item shows as Low. Leave empty for never."),
    )
    reorder_quantity = _quantity_field(
        _("Usual order quantity"), _("How much you usually order when it runs low.")
    )
    hsn_code = forms.CharField(
        label=_("HSN code"),
        max_length=12,
        required=False,
        widget=forms.TextInput(
            attrs={"class": "input input--short", "autocomplete": "off", "inputmode": "numeric"}
        ),
        help_text=_("4, 6 or 8 digits, from your supplier's bill."),
    )
    gst_rate = forms.ModelChoiceField(
        label=_("GST rate"),
        queryset=GstRate.objects.none(),
        required=False,
        empty_label=_("Not set"),
        widget=forms.Select(attrs={"class": "select"}),
        help_text=_("The rate on your supplier's bill. Purchase orders use it."),
        error_messages={"invalid_choice": _("Choose a GST rate from the list")},
    )
    notes = forms.CharField(
        label=_("Notes"),
        required=False,
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 3}),
    )

    def __init__(self, *args, business, item=None, show_price=True, **kwargs):
        super().__init__(*args, **kwargs)
        with scope(business=business):
            units = Unit.objects.for_business(business).filter(is_archived=False)
            categories = Category.objects.for_business(business).filter(is_archived=False)
            if item is not None:
                # An archived unit or category stays possible for an item that has it.
                units = units | Unit.objects.for_business(business).filter(pk=item.unit_id)
                if item.category_id:
                    categories = categories | Category.objects.for_business(business).filter(
                        pk=item.category_id
                    )
            self.fields["unit"].queryset = _units_in_order(units)
            # "Pipes", then "Pipes / PVC", "Pipes / GI", then the next top category.
            self.fields["category"].queryset = categories.select_related("parent").order_by(
                Coalesce("parent__name", "name"), F("parent").asc(nulls_first=True), "name"
            )
        rates = GstRate.objects.filter(is_active=True)
        if item is not None and item.gst_rate_id:
            rates = rates | GstRate.objects.filter(pk=item.gst_rate_id)
        self.fields["gst_rate"].queryset = rates.order_by("rate")
        if not show_price:
            del self.fields["purchase_price"]

    def clean_reorder_level(self):
        return self.cleaned_data["reorder_level"] or Decimal(0)

    def clean_reorder_quantity(self):
        return self.cleaned_data["reorder_quantity"] or Decimal(0)


def _units_in_order(units):
    """Standard units in the order of units.py (pcs, kg, ...), then the owner's own."""
    order = Case(
        *(When(system_key=u.key, then=Value(n)) for n, u in enumerate(SYSTEM_UNITS)),
        default=Value(len(SYSTEM_UNITS)),
    )
    return units.order_by(order, "name")


class NewItemForm(OnceForm, ItemForm):
    """Adding an item: the item form, plus how many are in stock today."""

    opening_quantity = _quantity_field(
        _("In stock now"),
        _("How many you have today. Saved as opening stock. Leave empty if none."),
    )

    def __init__(self, *args, show_stock=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not show_stock:
            del self.fields["opening_quantity"]


class ItemFilterForm(forms.Form):
    """The filters above the items list. Everything is optional; a value that doesn't
    fit (an old link, say) is ignored rather than refused."""

    STOCK_CHOICES = [
        ("", _("All items")),
        ("low", _("Low or out of stock")),
        ("out", _("Out of stock only")),
    ]
    SHOW_CHOICES = [("", _("Items in use")), ("archived", _("Archived items"))]

    q = forms.CharField(
        label=_("Search"),
        required=False,
        max_length=100,
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "type": "search",
                "autocomplete": "off",
                "enterkeyhint": "search",
            }
        ),
        help_text=_("Name, Gujarati or Hindi name, or code"),
    )
    category = forms.ModelChoiceField(
        label=_("Category"),
        queryset=Category.objects.none(),
        to_field_name="public_id",
        required=False,
        empty_label=_("All categories"),
        widget=forms.Select(attrs={"class": "select"}),
    )
    stock = forms.ChoiceField(
        label=_("Stock"),
        choices=STOCK_CHOICES,
        required=False,
        widget=forms.Select(attrs={"class": "select"}),
    )
    location = forms.ModelChoiceField(
        label=_("Location"),
        queryset=Location.objects.none(),
        to_field_name="public_id",
        required=False,
        empty_label=_("All locations"),
        widget=forms.Select(attrs={"class": "select"}),
    )
    sort = forms.ChoiceField(
        label=_("Sort by"),
        required=False,
        widget=forms.Select(attrs={"class": "select"}),
    )
    show = forms.ChoiceField(
        label=_("Show"),
        choices=SHOW_CHOICES,
        required=False,
        widget=forms.Select(attrs={"class": "select"}),
    )

    def __init__(self, *args, business, show_stock: bool, show_value: bool, **kwargs):
        super().__init__(*args, **kwargs)
        with scope(business=business):
            self.fields["category"].queryset = (
                Category.objects.for_business(business)
                .filter(is_archived=False)
                .select_related("parent")
                .order_by(
                    Coalesce("parent__name", "name"), F("parent").asc(nulls_first=True), "name"
                )
            )
            locations = Location.objects.for_business(business).filter(is_archived=False)
            self.fields["location"].queryset = locations.order_by("-is_default", "name")
            several_locations = locations.count() > 1
        sorts = [("", _("Name, or best match when searching")), ("code", _("Item code"))]
        if show_stock:
            sorts.append(("stock", _("Least in stock first")))
        if show_value:
            sorts.append(("value", _("Highest stock value first")))
        sorts.append(("newest", _("Newest first")))
        self.fields["sort"].choices = sorts
        if not show_stock:
            del self.fields["stock"]
        if not (show_stock and several_locations):
            del self.fields["location"]
        for field in self.fields.values():
            field.hide_optional = True  # every filter is optional: no "(optional)" on each

    def filters(self) -> Filters:
        """What to filter by: the valid parts of what was sent."""
        self.is_valid()
        data = getattr(self, "cleaned_data", {})
        return Filters(
            search=data.get("q") or "",
            category=data.get("category"),
            stock=data.get("stock") or "",
            location=data.get("location"),
            archived=data.get("show") == "archived",
            sort=data.get("sort") or "",
        )
