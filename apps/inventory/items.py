"""Business rules for items: add, edit, archive, restore. Views call these.

- An item code is made automatically when left empty: ITEM-0001, ITEM-0002, ... from the
  business's DocumentSequence (apps/businesses/numbering.py), so two people adding
  items at the same moment never get the same code.
- Names and codes are unique per business, ignoring case ("PVC pipe" = "pvc PIPE").
- Items are archived, never deleted: stock movements and purchase orders point at them.
- The unit, category and GST rate must belong to the same business (or, for GST, be
  a rate that is still offered). The forms only offer those; the service checks again,
  because a browser can send any ID.
- Adding an item can record how many are in stock now ("opening stock") in the same
  transaction, at the main location: either both are saved or neither.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.idempotency import claim
from apps.businesses.numbering import take_number
from apps.gst.hsn import clean_hsn

from . import stock
from .models import Category, Item, Location, Unit

EDITABLE = (
    "name",
    "local_name",
    "code",
    "category",
    "unit",
    "hsn_code",
    "gst_rate",
    "purchase_price",
    "reorder_level",
    "reorder_quantity",
    "preferred_supplier",
    "notes",
)


def _tidy(value: str) -> str:
    return " ".join((value or "").split())


def _check(business, item: Item, *, new_unit: bool = True, new_rate: bool = True) -> None:
    """Tidy and check an item before saving. `new_unit` / `new_rate`: whether the unit or
    GST rate is being chosen now. An archived unit or retired GST rate may stay on an item
    that already has it, but can't be chosen."""
    item.name = _tidy(item.name)
    item.local_name = _tidy(item.local_name)
    item.code = _tidy(item.code)
    if not item.name:
        raise ValidationError({"name": _("Enter the item's name")})
    try:
        item.hsn_code = clean_hsn(item.hsn_code)
    except ValidationError as error:
        raise ValidationError({"hsn_code": error.messages}) from error
    unit: Unit | None = item.unit if item.unit_id else None
    if unit is None or unit.business_id != business.pk:
        raise ValidationError({"unit": _("Choose a unit")})
    if unit.is_archived and new_unit:
        raise ValidationError({"unit": _("This unit is archived. Choose another one.")})
    category: Category | None = item.category if item.category_id else None
    if category is not None and category.business_id != business.pk:
        raise ValidationError({"category": _("Choose a category from the list")})
    supplier = item.preferred_supplier if item.preferred_supplier_id else None
    if supplier is not None and supplier.business_id != business.pk:
        raise ValidationError({"preferred_supplier": _("Choose a supplier from the list")})
    # The database constraints catch duplicates too, but only as a whole-form error;
    # checking here puts the message next to the right box.
    others = Item.objects.for_business(business).exclude(pk=item.pk)
    for field, value, taken, archived in (
        (
            "name",
            item.name,
            _("An item with this name already exists."),
            _("An archived item has this name. Restore it, or choose another name."),
        ),
        (
            "code",
            item.code,
            _("Another item already has this code."),
            _("An archived item has this code. Restore it, or choose another code."),
        ),
    ):
        same = others.filter(**{f"{field}__iexact": value}).first() if value else None
        if same is not None:
            raise ValidationError({field: archived if same.is_archived else taken})
    if item.gst_rate_id and not item.gst_rate.is_active and new_rate:
        raise ValidationError({"gst_rate": _("This GST rate is no longer used. Choose another.")})
    if not unit.allows_decimal:
        for field in ("reorder_level", "reorder_quantity"):
            value = getattr(item, field) or Decimal(0)
            if value != value.to_integral_value():
                raise ValidationError(
                    {
                        field: _("%(unit)s are counted in whole numbers. Enter a number like 3.")
                        % {"unit": unit.label}
                    }
                )


def _next_free_code(business) -> str:
    """ITEM-0001 style. Skips codes someone already typed by hand."""
    while True:
        code = f"ITEM-{take_number(business, 'item'):04d}"
        if not Item.objects.for_business(business).filter(code__iexact=code).exists():
            return code


@transaction.atomic
def create_item(
    *, business, by, name: str, unit: Unit, opening_quantity=None, key=None, **fields
) -> Item:
    """Add an item. `opening_quantity`: how many are in stock now (at the main location,
    valued at the purchase price if there is one). `key`: the form's one-time key, so a
    double tap adds the item once (raises AlreadySaved the second time)."""
    unknown = set(fields) - set(EDITABLE)
    if unknown:
        raise TypeError(f"Not item fields: {sorted(unknown)}")
    claim(business, key, by)
    with scope(business=business):
        item = Item(business=business, name=name, unit=unit, created_by=by, **fields)
        _check(business, item)
        if not item.code:
            item.code = _next_free_code(business)
        item.full_clean()  # also checks the unique name and code
        item.save()
        audit.record(business, by, "item.created", target=item, label=item.name)
        if opening_quantity:
            main = Location.objects.for_business(business).get(is_default=True)
            try:
                stock.opening_stock(
                    business=business,
                    by=by,
                    item=item,
                    location=main,
                    quantity=opening_quantity,
                    unit_cost=item.purchase_price,
                )
            except ValidationError as error:
                # Show it next to the "In stock now" box, not the form's top.
                messages = (
                    error.message_dict.get("quantity") if hasattr(error, "error_dict") else None
                )
                raise ValidationError({"opening_quantity": messages or error.messages}) from error
    return item


class RowProblem(Exception):
    """Adding several items: row `index` (from 0) can't be saved. Nothing was saved."""

    def __init__(self, index: int, error: ValidationError):
        super().__init__(index, error)
        self.index, self.error = index, error


@transaction.atomic
def add_items(*, business, by, rows: list[dict], key=None) -> list[Item]:
    """Add a few items at once (first-login setup): all of them or none. Each row has
    name, unit and opening_quantity."""
    claim(business, key, by)
    added = []
    for index, row in enumerate(rows):
        try:
            added.append(create_item(business=business, by=by, **row))
        except ValidationError as error:
            raise RowProblem(index, error) from error
    return added


@transaction.atomic
def update_item(*, item: Item, by, **fields) -> Item:
    unknown = set(fields) - set(EDITABLE)
    if unknown:
        raise TypeError(f"Not item fields: {sorted(unknown)}")
    business = item.business
    with scope(business=business):
        before = {name: _plain(getattr(item, name)) for name in fields}
        unit_before, rate_before = item.unit_id, item.gst_rate_id
        for name, value in fields.items():
            setattr(item, name, value)
        _check(
            business,
            item,
            new_unit=item.unit_id != unit_before,
            new_rate=item.gst_rate_id != rate_before,
        )
        if not item.code:
            item.code = _next_free_code(business)
        item.full_clean()  # also checks the unique name and code
        changes = {
            # "name" means the business name in the Activity log's labels.
            ("item_name" if name == "name" else name): [before[name], _plain(getattr(item, name))]
            for name in fields
            if before[name] != _plain(getattr(item, name))
        }
        if not changes:
            return item
        item.updated_by = by
        # Only what was changed. A plain save() writes every column as it was when the page
        # loaded the item, and would put back an old average cost if goods came in since.
        item.save(update_fields=[*fields, "code", "updated_by", "updated_at"])
        audit.record(business, by, "item.updated", target=item, label=item.name, changes=changes)
    return item


@transaction.atomic
def archive_item(*, item: Item, by) -> Item:
    """Hide the item from lists and forms. Its history stays, and it can be restored."""
    return _set_archived(item, by, True, "item.archived")


@transaction.atomic
def restore_item(*, item: Item, by) -> Item:
    return _set_archived(item, by, False, "item.restored")


def _set_archived(item: Item, by, archived: bool, action: str) -> Item:
    if item.is_archived == archived:
        return item
    item.is_archived = archived
    item.updated_by = by
    item.save(update_fields=["is_archived", "updated_by", "updated_at"])
    with scope(business=item.business):
        audit.record(item.business, by, action, target=item, label=item.name)
    return item


def _plain(value):
    """A value the Activity log can store as JSON and show to people."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"  # 10.000 -> "10", 2.500 -> "2.5"
    if hasattr(value, "_meta"):  # a unit, category or GST rate: store what people read
        return str(value)
    return value
