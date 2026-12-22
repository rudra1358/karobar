"""Business rules for units, categories and locations: the lists items are sorted by.

All three are archived, never deleted: items and stock movements point at them.
Archiving only hides one from new choices; items that already use it keep it.

- Units: the standard ones can't be renamed (their names are translated), only
  archived. Owners add their own, like "tin" or "carton".
- Categories: one level deep (D-041). A category with categories inside it can't go
  inside another one, and can't be archived until those are moved or archived.
- Locations: the default one ("Main") can't be archived. A location that still holds
  stock can't be archived either: move it or use it up first, so no stock is hidden.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django_scopes import scope

from apps.businesses import audit

from .models import Category, Location, StockLevel, Unit


def _tidy(value: str) -> str:
    return " ".join((value or "").split())


def _save_new(business, by, obj, action: str):
    obj.business, obj.created_by = business, by
    obj.full_clean()
    obj.save()
    audit.record(business, by, action, target=obj, label=str(obj))
    return obj


def _save_changes(obj, by, fields: dict, action: str):
    before = {name: getattr(obj, name) for name in fields}
    for name, value in fields.items():
        setattr(obj, name, value)
    obj.full_clean()
    changes = {
        _LOG_FIELD.get(name, name): [_plain(before[name]), _plain(getattr(obj, name))]
        for name in fields
        if before[name] != getattr(obj, name)
    }
    if changes:
        obj.updated_by = by
        obj.save()
        audit.record(obj.business, by, action, target=obj, label=str(obj), changes=changes)
    return obj


def _set_archived(obj, by, archived: bool, action: str):
    if obj.is_archived != archived:
        obj.is_archived = archived
        obj.updated_by = by
        obj.save(update_fields=["is_archived", "updated_by", "updated_at"])
        audit.record(obj.business, by, action, target=obj, label=str(obj))
    return obj


# Activity log labels: "name" already means the business name there.
_LOG_FIELD = {"name": "list_name", "parent": "category", "allows_decimal": "allows_decimal"}


def _plain(value):
    if value is None or isinstance(value, bool | int | str):
        return value
    return str(value)


# --- Units ------------------------------------------------------------------------------


def _check_unit_name(business, name: str, unit: Unit | None = None) -> str:
    name = _tidy(name)
    if not name:
        raise ValidationError({"name": _("Enter a name for the unit")})
    taken = Unit.objects.for_business(business).filter(system_key="", name__iexact=name)
    if unit is not None:
        taken = taken.exclude(pk=unit.pk)
    # Not "kg" or "Pieces" again either: a standard unit already has that name.
    standard = Unit.objects.for_business(business).exclude(system_key="")
    names = {str(u.label).casefold() for u in standard} | {u.short.casefold() for u in standard}
    if taken.exists() or name.casefold() in names:
        raise ValidationError({"name": _("A unit with this name already exists.")})
    return name


@transaction.atomic
def create_unit(*, business, by, name: str, symbol: str = "", allows_decimal: bool = False):
    with scope(business=business):
        name = _check_unit_name(business, name)
        unit = Unit(name=name, symbol=_tidy(symbol), allows_decimal=allows_decimal)
        return _save_new(business, by, unit, "unit.created")


@transaction.atomic
def update_unit(*, unit: Unit, by, name: str, symbol: str = "", allows_decimal: bool = False):
    if unit.system_key:
        raise ValidationError(_("Standard units can't be changed. You can archive them."))
    with scope(business=unit.business):
        name = _check_unit_name(unit.business, name, unit)
        fields = {"name": name, "symbol": _tidy(symbol), "allows_decimal": allows_decimal}
        return _save_changes(unit, by, fields, "unit.updated")


@transaction.atomic
def archive_unit(*, unit: Unit, by):
    with scope(business=unit.business):
        return _set_archived(unit, by, True, "unit.archived")


@transaction.atomic
def restore_unit(*, unit: Unit, by):
    with scope(business=unit.business):
        return _set_archived(unit, by, False, "unit.restored")


@transaction.atomic
def choose_units(*, business, by, chosen) -> None:
    """First-login setup: the units ticked stay (or come back); the others are archived.
    Items that already use an archived unit keep it (D-048)."""
    chosen = {unit.pk for unit in chosen}
    if not chosen:
        raise ValidationError({"units": _("Tick at least one unit")})
    with scope(business=business):
        for unit in Unit.objects.for_business(business).select_for_update().order_by("pk"):
            _set_archived(
                unit,
                by,
                unit.pk not in chosen,
                "unit.restored" if unit.pk in chosen else "unit.archived",
            )


# --- Categories -------------------------------------------------------------------------


def _check_category(business, name: str, parent: Category | None, category=None):
    name = _tidy(name)
    if not name:
        raise ValidationError({"name": _("Enter a name for the category")})
    taken = Category.objects.for_business(business).filter(name__iexact=name)
    if category is not None:
        taken = taken.exclude(pk=category.pk)
    if taken.exists():
        raise ValidationError({"name": _("A category with this name already exists.")})
    if parent is not None:
        if parent.business_id != business.pk or parent.is_archived:
            raise ValidationError({"parent": _("Choose a category from the list")})
        if parent.parent_id is not None:
            raise ValidationError(
                {"parent": _("A category inside another can't have categories inside it.")}
            )
        if category is not None and parent.pk == category.pk:
            raise ValidationError({"parent": _("A category can't be inside itself.")})
        if category is not None and category.children.exists():
            raise ValidationError(
                {"parent": _("This category has categories inside it, so it stays at the top.")}
            )
    return name


@transaction.atomic
def create_category(*, business, by, name: str, parent: Category | None = None):
    with scope(business=business):
        name = _check_category(business, name, parent)
        return _save_new(business, by, Category(name=name, parent=parent), "category.created")


@transaction.atomic
def update_category(*, category: Category, by, name: str, parent: Category | None = None):
    with scope(business=category.business):
        name = _check_category(category.business, name, parent, category)
        fields = {"name": name, "parent": parent}
        return _save_changes(category, by, fields, "category.updated")


@transaction.atomic
def archive_category(*, category: Category, by):
    with scope(business=category.business):
        if category.children.filter(is_archived=False).exists():
            raise ValidationError(
                _("Archive or move the categories inside it first. Items keep their category.")
            )
        return _set_archived(category, by, True, "category.archived")


@transaction.atomic
def restore_category(*, category: Category, by):
    with scope(business=category.business):
        if category.parent_id and category.parent.is_archived:
            raise ValidationError(_("Restore %(parent)s first.") % {"parent": category.parent.name})
        return _set_archived(category, by, False, "category.restored")


# --- Locations --------------------------------------------------------------------------


def _check_location_name(business, name: str, location=None) -> str:
    name = _tidy(name)
    if not name:
        raise ValidationError({"name": _("Enter a name for the location")})
    taken = Location.objects.for_business(business).filter(name__iexact=name)
    if location is not None:
        taken = taken.exclude(pk=location.pk)
    if taken.exists():
        raise ValidationError({"name": _("A location with this name already exists.")})
    return name


@transaction.atomic
def create_location(*, business, by, name: str, address: str = "", state: str = ""):
    with scope(business=business):
        name = _check_location_name(business, name)
        location = Location(name=name, address=address.strip(), state=state)
        return _save_new(business, by, location, "location.created")


@transaction.atomic
def update_location(*, location: Location, by, name: str, address: str = "", state: str = ""):
    with scope(business=location.business):
        name = _check_location_name(location.business, name, location)
        fields = {"name": name, "address": address.strip(), "state": state}
        return _save_changes(location, by, fields, "location.updated")


@transaction.atomic
def archive_location(*, location: Location, by):
    if location.is_default:
        raise ValidationError(_("The main location can't be archived."))
    with scope(business=location.business):
        # Lock its stock rows, so stock can't arrive while we check it's empty.
        levels = StockLevel.objects.for_business(location.business).filter(location=location)
        if any(level.quantity != 0 for level in levels.select_for_update()):
            raise ValidationError(
                _("There is still stock at %(name)s. Move it or use it up first.")
                % {"name": location.name}
            )
        return _set_archived(location, by, True, "location.archived")


@transaction.atomic
def restore_location(*, location: Location, by):
    with scope(business=location.business):
        return _set_archived(location, by, False, "location.restored")
