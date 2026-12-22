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
from apps.core.forms import number_errors as _number_errors
from apps.gst.models import GstRate
from apps.gst.states import state_choices
from apps.suppliers.models import Supplier

from .item_list import Filters
from .models import Category, Location, MovementKind, Unit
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
    state = forms.ChoiceField(
        label=_("State"),
        required=False,
        choices=(),
        widget=forms.Select(attrs={"class": "select"}),
        help_text=_(
            "Only if it's in a different state from the business. It decides which GST applies."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["state"].choices = [("", _("Same as the business")), *state_choices()]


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


class UnitMultipleChoiceField(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj: Unit) -> str:
        return obj.label if obj.short == obj.label else f"{obj.label} ({obj.short})"


class UnitsForm(forms.Form):
    """First-login setup: tick the units the business uses."""

    units = UnitMultipleChoiceField(
        label=_("Units you use"),
        help_text=_("Only these are offered when you add an item. You can change them later."),
        queryset=Unit.objects.none(),
        to_field_name="public_id",
        widget=forms.CheckboxSelectMultiple,
        error_messages={"required": _("Tick at least one unit")},
    )

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)
        with scope(business=business):
            units = _units_in_order(Unit.objects.for_business(business))
            self.fields["units"].queryset = units
            if not self.is_bound:
                self.initial["units"] = [u.public_id for u in units if not u.is_archived]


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
    preferred_supplier = forms.ModelChoiceField(
        label=_("Usual supplier"),
        queryset=Supplier.objects.none(),
        to_field_name="public_id",
        required=False,
        empty_label=_("Not set"),
        widget=forms.Select(attrs={"class": "select"}),
        help_text=_("Reordering from low stock puts this item on an order to them."),
        error_messages={"invalid_choice": _("Choose a supplier from the list")},
    )
    notes = forms.CharField(
        label=_("Notes"),
        required=False,
        widget=forms.Textarea(attrs={"class": "textarea", "rows": 3}),
    )

    def __init__(self, *args, business, item=None, show_price=True, show_suppliers=True, **kwargs):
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
        if show_suppliers:
            with scope(business=business):
                suppliers = Supplier.objects.for_business(business).filter(is_archived=False)
                if item is not None and item.preferred_supplier_id:
                    suppliers = suppliers | Supplier.objects.for_business(business).filter(
                        pk=item.preferred_supplier_id
                    )
                self.fields["preferred_supplier"].queryset = suppliers.order_by("name")
        else:
            del self.fields["preferred_supplier"]  # supplier names need suppliers.view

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


# --- Stock in / out / count / transfer / undo -------------------------------------------
# Each is a OnceForm: a double tap saves once (D-011). Quantities are checked again by
# the stock service (apps/inventory/stock.py), which also knows the unit's rules.


def _amount_field(label, *, required=True, minimum=Decimal("0.001"), help_text="") -> NumberField:
    errors = _number_errors(3)
    errors["required"] = _("Enter the quantity")
    errors["min_value"] = _("Enter more than 0") if minimum > 0 else _("Enter 0 or more")
    return NumberField(
        label=label,
        help_text=help_text,
        required=required,
        max_digits=14,
        decimal_places=3,
        min_value=minimum,
        widget=number_input("input--short"),
        error_messages=errors,
    )


def _note_field(label=None, help_text="") -> forms.CharField:
    return forms.CharField(
        label=label or _("Note"),
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        help_text=help_text,
    )


class LocationChoiceField(forms.ModelChoiceField):
    def __init__(self, label, **kwargs):
        super().__init__(
            label=label,
            queryset=Location.objects.none(),
            to_field_name="public_id",
            empty_label=None,
            widget=forms.Select(attrs={"class": "select"}),
            error_messages={
                "required": _("Choose a location"),
                "invalid_choice": _("Choose a location from the list"),
            },
            **kwargs,
        )


class StockForm(OnceForm):
    """What the stock forms share: the business's active locations, main one first.
    With a single location the box is hidden (D-041): there is nothing to choose."""

    location_fields = ("location",)

    def __init__(self, *args, business, item, **kwargs):
        super().__init__(*args, **kwargs)
        self.item = item
        with scope(business=business):
            active = Location.objects.for_business(business).filter(is_archived=False)
            active = active.order_by("-is_default", "name")
            locations = list(active)
        self.several_locations = len(locations) > 1
        self.only_location = None if self.several_locations else locations[0]
        for name in self.location_fields:
            field = self.fields[name]
            field.queryset = active
            if not self.is_bound and name not in self.initial:
                self.initial[name] = locations[0]
            if not self.several_locations:
                field.widget = forms.HiddenInput()
                field.required = False  # nothing to choose: clean() fills in the only one

    def clean(self):
        cleaned = super().clean()
        if self.only_location is not None:
            for name in self.location_fields:
                if not cleaned.get(name) and name not in self.errors:
                    cleaned[name] = self.only_location
        return cleaned


class StockInForm(StockForm):
    quantity = _amount_field(_("Quantity"))
    location = LocationChoiceField(_("Where it went"))
    unit_cost = NumberField(
        label=_("Cost per unit"),
        required=False,
        max_digits=14,
        decimal_places=2,
        min_value=Decimal(0),
        widget=number_input("input--short"),
        help_text=_("Before GST. Leave empty if you don't know: the average cost stays as it is."),
        error_messages=_number_errors(2),
    )
    note = _note_field(help_text=_("Where it came from, a bill number, anything useful."))

    def __init__(self, *args, show_price=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].label = _("Quantity in %(unit)s") % {"unit": self.item.unit.label}
        self.fields["unit_cost"].label = _("Cost per %(unit)s") % {"unit": self.item.unit.short}
        if not show_price:
            del self.fields["unit_cost"]


class StockOutForm(StockForm):
    quantity = _amount_field(_("Quantity"))
    location = LocationChoiceField(_("Taken from"))
    reason = forms.ChoiceField(
        label=_("Why did it go out?"),
        widget=forms.RadioSelect,
        error_messages={"required": _("Choose why the stock went out")},
    )
    note = _note_field(help_text=_("Who took it, which job, a bill number: anything useful."))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].label = _("Quantity in %(unit)s") % {"unit": self.item.unit.label}
        kinds = MovementKind
        self.fields["reason"].choices = [
            (kinds.STOCK_OUT_USED, _("Used in work")),
            (kinds.STOCK_OUT_SOLD, _("Sold")),
            (kinds.DAMAGE_WASTAGE, _("Damaged or wasted")),
            (kinds.RETURN_TO_SUPPLIER, _("Returned to the supplier")),
            (kinds.STOCK_OUT_OTHER, _("Other (say why in the note)")),
        ]


class CountForm(StockForm):
    """Correct count. `expected` is the quantity the page showed; if it has changed by
    the time this is saved, the page shows the new figure instead (StockChanged)."""

    location = LocationChoiceField(_("Location counted"))
    counted = _amount_field(_("Counted quantity"), minimum=Decimal(0))
    expected = forms.DecimalField(max_digits=14, decimal_places=3, widget=forms.HiddenInput)
    note = _note_field(
        _("Reason"), help_text=_("For example: found 2 broken, or a sale wasn't recorded.")
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["counted"].label = _("How many %(unit)s did you count?") % {
            "unit": self.item.unit.label
        }
        # The location is chosen before the form (the page's ?location=), so the figure
        # shown is the one for that place.
        self.fields["location"].widget = forms.HiddenInput()


class TransferForm(StockForm):
    location_fields = ("from_location", "to_location")

    quantity = _amount_field(_("Quantity"))
    from_location = LocationChoiceField(_("Move from"))
    to_location = LocationChoiceField(_("Move to"))
    note = _note_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].label = _("Quantity in %(unit)s") % {"unit": self.item.unit.label}
        choices = list(self.fields["to_location"].queryset)
        if not self.is_bound and len(choices) > 1:
            self.initial["from_location"], self.initial["to_location"] = choices[0], choices[1]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("from_location") and cleaned.get("from_location") == cleaned.get(
            "to_location"
        ):
            self.add_error("to_location", _("Choose a different location to move it to"))
        return cleaned


class UndoForm(OnceForm):
    note = _note_field(_("Why undo it?"), help_text=_("For example: typed 100 instead of 10."))


# --- Import -----------------------------------------------------------------------------


class ImportForm(forms.Form):
    kind = forms.ChoiceField(
        label=_("What are you adding?"),
        widget=forms.RadioSelect,
        error_messages={"required": _("Choose what the file has in it")},
    )
    file = forms.FileField(
        label=_("File"),
        help_text=_("Excel (.xlsx) or CSV, up to 5 MB and 2,000 rows."),
        widget=forms.FileInput(attrs={"class": "input input--file", "accept": ".xlsx,.csv"}),
        error_messages={
            "required": _("Choose the file to upload"),
            "empty": _("The file is empty."),
        },
    )

    def __init__(self, *args, choices: list[tuple[str, str]], **kwargs):
        """`choices`: the kinds of import this person may do on this page."""
        super().__init__(*args, **kwargs)
        self.fields["kind"].choices = choices
        if len(choices) == 1:
            self.fields["kind"].widget = forms.HiddenInput()
        if not self.is_bound and choices:
            self.initial["kind"] = choices[0][0]


# --- First-login setup: a few items by hand ---------------------------------------------


class QuickItemForm(forms.Form):
    """One row of the setup step "Add your items". A row left as it was is ignored."""

    name = forms.CharField(
        label=_("Item name"),
        max_length=120,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        error_messages={"required": _("Enter the item's name")},
    )
    unit = UnitChoiceField(
        label=_("Unit"),
        queryset=Unit.objects.none(),
        to_field_name="public_id",
        empty_label=None,
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={"invalid_choice": _("Choose a unit from the list")},
    )
    opening_quantity = _quantity_field(_("In stock now"), "")

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)
        with scope(business=business):
            units = _units_in_order(Unit.objects.for_business(business).filter(is_archived=False))
            first = units.first()
        self.fields["unit"].queryset = units
        # The unit starts on the first one (pcs): a row nobody typed in is "unchanged",
        # so the formset skips it.
        self.fields["unit"].initial = first.public_id if first else None
        self.fields["opening_quantity"].hide_optional = True


QuickItemFormSet = forms.formset_factory(
    QuickItemForm, extra=5, max_num=5, absolute_max=5, validate_max=True
)


class QuickItemsForm(OnceForm):
    """The one-time key for the "Add your items" step (its rows are QuickItemFormSet)."""
