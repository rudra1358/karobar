"""Pages for units, categories and locations (D-038).

Units and categories: anyone who can add and edit items (Owner, Manager), because they
need a new one while adding an item. Locations and the stock rule: the Owner (Settings).

Every page follows the same shape as the Roles page: a list with the archived ones
below it, a form to add, a form to change with an Archive button, and Restore.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.businesses import services as business_services
from apps.businesses.decorators import permission_required

from . import catalogue
from .forms import CategoryForm, LocationForm, StockRulesForm, UnitForm
from .models import Category, Location, Unit

ACTIVE_ITEMS = Count("items", filter=Q(items__is_archived=False))


def _save_or_errors(form, call):
    """Run a service; put its ValidationError on the form. Returns the result or None."""
    try:
        return call()
    except ValidationError as error:
        if hasattr(error, "error_dict"):
            for field, errors in error.error_dict.items():
                form.add_error(field if field in form.fields else None, errors)
        else:
            form.add_error(None, error)
        return None


def _archive_or_message(request, call, done: str) -> bool:
    try:
        call()
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return False
    messages.success(request, done)
    return True


# --- Units ------------------------------------------------------------------------------


def _unit(request, public_id) -> Unit:
    return get_object_or_404(Unit.objects.for_business(request.business), public_id=public_id)


@permission_required("items.manage")
def unit_list(request: HttpRequest) -> HttpResponse:
    units = Unit.objects.for_business(request.business).annotate(item_count=ACTIVE_ITEMS)
    current = sorted((u for u in units if not u.is_archived), key=_unit_order)
    archived = sorted((u for u in units if u.is_archived), key=_unit_order)
    return render(request, "inventory/unit_list.html", {"current": current, "archived": archived})


def _unit_order(unit: Unit):
    # Standard units first, in the order of apps/inventory/units.py; then the owner's own.
    from .units import SYSTEM_UNITS

    keys = [u.key for u in SYSTEM_UNITS]
    if unit.system_key:
        return (0, keys.index(unit.system_key), "")
    return (1, 0, unit.name.casefold())


@permission_required("items.manage")
def unit_create(request: HttpRequest) -> HttpResponse:
    form = UnitForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        unit = _save_or_errors(
            form,
            lambda: catalogue.create_unit(
                business=request.business, by=request.user, **form.cleaned_data
            ),
        )
        if unit:
            messages.success(request, _("The unit %(name)s is ready.") % {"name": unit.label})
            return redirect("inventory:unit_list")
    return render(request, "inventory/unit_form.html", {"form": form, "unit": None})


@permission_required("items.manage")
def unit_detail(request: HttpRequest, public_id) -> HttpResponse:
    unit = _unit(request, public_id)
    initial = {"name": unit.name, "symbol": unit.symbol, "allows_decimal": unit.allows_decimal}
    form = None if unit.system_key else UnitForm(request.POST or None, initial=initial)
    if form is not None and request.method == "POST" and form.is_valid():
        saved = _save_or_errors(
            form, lambda: catalogue.update_unit(unit=unit, by=request.user, **form.cleaned_data)
        )
        if saved:
            messages.success(request, _("The unit %(name)s is saved.") % {"name": saved.label})
            return redirect("inventory:unit_list")
    return render(request, "inventory/unit_form.html", {"form": form, "unit": unit})


@require_POST
@permission_required("items.manage")
def unit_archive(request: HttpRequest, public_id) -> HttpResponse:
    unit = _unit(request, public_id)
    _archive_or_message(
        request,
        lambda: catalogue.archive_unit(unit=unit, by=request.user),
        _("The unit %(name)s is archived. Items that use it keep it.") % {"name": unit.label},
    )
    return redirect("inventory:unit_list")


@require_POST
@permission_required("items.manage")
def unit_restore(request: HttpRequest, public_id) -> HttpResponse:
    unit = _unit(request, public_id)
    catalogue.restore_unit(unit=unit, by=request.user)
    messages.success(request, _("The unit %(name)s can be chosen again.") % {"name": unit.label})
    return redirect("inventory:unit_list")


# --- Categories -------------------------------------------------------------------------


def _category(request, public_id) -> Category:
    categories = Category.objects.for_business(request.business)
    return get_object_or_404(categories, public_id=public_id)


@permission_required("items.manage")
def category_list(request: HttpRequest) -> HttpResponse:
    categories = list(
        Category.objects.for_business(request.business)
        .select_related("parent")
        .annotate(item_count=ACTIVE_ITEMS)
    )
    current = [c for c in categories if not c.is_archived]
    tops = sorted((c for c in current if c.parent_id is None), key=lambda c: c.name.casefold())
    rows = []
    for top in tops:
        rows.append((top, False))
        children = [c for c in current if c.parent_id == top.pk]
        rows += [(child, True) for child in sorted(children, key=lambda c: c.name.casefold())]
    archived = sorted((c for c in categories if c.is_archived), key=lambda c: c.name.casefold())
    return render(request, "inventory/category_list.html", {"rows": rows, "archived": archived})


@permission_required("items.manage")
def category_create(request: HttpRequest) -> HttpResponse:
    form = CategoryForm(request.POST or None, business=request.business)
    if request.method == "POST" and form.is_valid():
        category = _save_or_errors(
            form,
            lambda: catalogue.create_category(
                business=request.business,
                by=request.user,
                name=form.cleaned_data["name"],
                parent=form.cleaned_data.get("parent"),
            ),
        )
        if category:
            messages.success(
                request, _("The category %(name)s is ready.") % {"name": category.name}
            )
            return redirect("inventory:category_list")
    return render(request, "inventory/category_form.html", {"form": form, "category": None})


@permission_required("items.manage")
def category_detail(request: HttpRequest, public_id) -> HttpResponse:
    category = _category(request, public_id)
    initial = {"name": category.name, "parent": category.parent}
    form = CategoryForm(
        request.POST or None, initial=initial, business=request.business, category=category
    )
    if request.method == "POST" and form.is_valid():
        saved = _save_or_errors(
            form,
            lambda: catalogue.update_category(
                category=category,
                by=request.user,
                name=form.cleaned_data["name"],
                parent=form.cleaned_data.get("parent", category.parent),
            ),
        )
        if saved:
            messages.success(request, _("The category %(name)s is saved.") % {"name": saved.name})
            return redirect("inventory:category_list")
    return render(request, "inventory/category_form.html", {"form": form, "category": category})


@require_POST
@permission_required("items.manage")
def category_archive(request: HttpRequest, public_id) -> HttpResponse:
    category = _category(request, public_id)
    done = _archive_or_message(
        request,
        lambda: catalogue.archive_category(category=category, by=request.user),
        _("The category %(name)s is archived. Items in it keep it.") % {"name": category.name},
    )
    if not done:
        return redirect("inventory:category_detail", public_id=category.public_id)
    return redirect("inventory:category_list")


@require_POST
@permission_required("items.manage")
def category_restore(request: HttpRequest, public_id) -> HttpResponse:
    category = _category(request, public_id)
    _archive_or_message(
        request,
        lambda: catalogue.restore_category(category=category, by=request.user),
        _("The category %(name)s can be chosen again.") % {"name": category.name},
    )
    return redirect("inventory:category_list")


# --- Locations and the stock rule (Owner) ------------------------------------------------


def _location(request, public_id) -> Location:
    locations = Location.objects.for_business(request.business)
    return get_object_or_404(locations, public_id=public_id)


@permission_required("settings.manage")
def location_list(request: HttpRequest) -> HttpResponse:
    locations = list(Location.objects.for_business(request.business))
    return render(
        request,
        "inventory/location_list.html",
        {
            "current": [loc for loc in locations if not loc.is_archived],
            "archived": [loc for loc in locations if loc.is_archived],
        },
    )


@permission_required("settings.manage")
def location_create(request: HttpRequest) -> HttpResponse:
    form = LocationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        location = _save_or_errors(
            form,
            lambda: catalogue.create_location(
                business=request.business, by=request.user, **form.cleaned_data
            ),
        )
        if location:
            messages.success(
                request,
                _("%(name)s is added. Stock pages now ask which location.")
                % {"name": location.name},
            )
            return redirect("inventory:location_list")
    return render(request, "inventory/location_form.html", {"form": form, "location": None})


@permission_required("settings.manage")
def location_detail(request: HttpRequest, public_id) -> HttpResponse:
    location = _location(request, public_id)
    initial = {"name": location.name, "address": location.address, "state": location.state}
    form = LocationForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        saved = _save_or_errors(
            form,
            lambda: catalogue.update_location(
                location=location, by=request.user, **form.cleaned_data
            ),
        )
        if saved:
            messages.success(request, _("%(name)s is saved.") % {"name": saved.name})
            return redirect("inventory:location_list")
    return render(request, "inventory/location_form.html", {"form": form, "location": location})


@require_POST
@permission_required("settings.manage")
def location_archive(request: HttpRequest, public_id) -> HttpResponse:
    location = _location(request, public_id)
    done = _archive_or_message(
        request,
        lambda: catalogue.archive_location(location=location, by=request.user),
        _("%(name)s is archived.") % {"name": location.name},
    )
    if not done:
        return redirect("inventory:location_detail", public_id=location.public_id)
    return redirect("inventory:location_list")


@require_POST
@permission_required("settings.manage")
def location_restore(request: HttpRequest, public_id) -> HttpResponse:
    location = _location(request, public_id)
    catalogue.restore_location(location=location, by=request.user)
    messages.success(request, _("%(name)s can be used again.") % {"name": location.name})
    return redirect("inventory:location_list")


@require_POST
@permission_required("settings.manage")
def stock_rules(request: HttpRequest) -> HttpResponse:
    """The "Stock" part of the Settings page posts here."""
    form = StockRulesForm(request.POST)
    form.is_valid()  # a checkbox: always valid (missing means unticked)
    business_services.set_stock_rules(
        business=request.business,
        by=request.user,
        allow_negative_stock=form.cleaned_data["allow_negative_stock"],
    )
    messages.success(request, _("The stock rule is saved."))
    return redirect("businesses:settings")
