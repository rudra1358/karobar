"""Business rules for suppliers: add, change, archive, restore. Views call these.

- Names are unique per business, ignoring case, archived suppliers included.
- A GST-registered or composition supplier needs a valid GSTIN (format and checksum).
  Its first two digits are a state code: if no state is chosen, the GSTIN's state is
  used; if a different state is chosen, the supplier is saved and the pages warn
  (brief 8.4), because a supplier's office can be in one state and its GSTIN in another
  only by mistake, but the owner may know better.
- The PAN is the GSTIN's characters 3 to 12; it's filled in from the GSTIN if empty.
- Suppliers are archived, never deleted: orders and payments point at them.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.idempotency import claim
from apps.gst.gstin import validate_gstin
from apps.gst.states import get_state

from .models import Registration, Supplier

EDITABLE = (
    "name",
    "contact_person",
    "phone",
    "whatsapp",
    "email",
    "address",
    "city",
    "state",
    "pin_code",
    "registration",
    "gstin",
    "pan",
    "payment_days",
    "opening_balance",
    "notes",
)


def _tidy(value) -> str:
    return " ".join((value or "").split())


def _check(business, supplier: Supplier) -> None:
    supplier.name = _tidy(supplier.name)
    supplier.contact_person = _tidy(supplier.contact_person)
    supplier.city = _tidy(supplier.city)
    supplier.email = (supplier.email or "").strip()
    supplier.pan = (supplier.pan or "").replace(" ", "").upper()
    if not supplier.name:
        raise ValidationError({"name": _("Enter the supplier's name")})
    same = (
        Supplier.objects.for_business(business)
        .exclude(pk=supplier.pk)
        .filter(name__iexact=supplier.name)
        .first()
    )
    if same is not None:
        raise ValidationError(
            {
                "name": _("An archived supplier has this name. Restore it, or choose another name.")
                if same.is_archived
                else _("A supplier with this name already exists.")
            }
        )
    if supplier.registration == Registration.UNREGISTERED:
        supplier.gstin = ""
    else:
        if not (supplier.gstin or "").strip():
            raise ValidationError({"gstin": _("Enter the GSTIN, or choose Not GST registered")})
        try:
            supplier.gstin = validate_gstin(supplier.gstin)
        except ValidationError as error:
            raise ValidationError({"gstin": error.messages}) from error
        state = get_state(supplier.gstin_state)
        if not supplier.state and state is not None and not state.legacy:
            supplier.state = state.code
        if not supplier.pan:
            supplier.pan = supplier.gstin[2:12]
        elif supplier.pan != supplier.gstin[2:12]:
            raise ValidationError(
                {"pan": _("The PAN is part of the GSTIN (characters 3 to 12). They don't match.")}
            )


@transaction.atomic
def create_supplier(*, business, by, name: str, key=None, **fields) -> Supplier:
    """Add a supplier. `key`: the form's one-time key (a double tap adds it once)."""
    unknown = set(fields) - set(EDITABLE)
    if unknown:
        raise TypeError(f"Not supplier fields: {sorted(unknown)}")
    claim(business, key, by)
    with scope(business=business):
        supplier = Supplier(business=business, name=name, created_by=by, **fields)
        _check(business, supplier)
        supplier.full_clean()
        supplier.save()
        audit.record(business, by, "supplier.created", target=supplier, label=supplier.name)
    return supplier


@transaction.atomic
def update_supplier(*, supplier: Supplier, by, **fields) -> Supplier:
    unknown = set(fields) - set(EDITABLE)
    if unknown:
        raise TypeError(f"Not supplier fields: {sorted(unknown)}")
    business = supplier.business
    with scope(business=business):
        before = {name: _plain(getattr(supplier, name)) for name in EDITABLE}
        for name, value in fields.items():
            setattr(supplier, name, value)
        _check(business, supplier)
        supplier.full_clean()
        changes = {
            # "name" and "state" mean the business's in the Activity log's labels.
            ("supplier_name" if name == "name" else name): [
                before[name],
                _plain(getattr(supplier, name)),
            ]
            for name in EDITABLE
            if before[name] != _plain(getattr(supplier, name))
        }
        if not changes:
            return supplier
        supplier.updated_by = by
        supplier.save()
        audit.record(
            business, by, "supplier.updated", target=supplier, label=supplier.name, changes=changes
        )
    return supplier


@transaction.atomic
def archive_supplier(*, supplier: Supplier, by) -> Supplier:
    """Hide the supplier from lists and forms. Its orders and payments stay."""
    return _set_archived(supplier, by, True, "supplier.archived")


@transaction.atomic
def restore_supplier(*, supplier: Supplier, by) -> Supplier:
    return _set_archived(supplier, by, False, "supplier.restored")


def _set_archived(supplier: Supplier, by, archived: bool, action: str) -> Supplier:
    if supplier.is_archived == archived:
        return supplier
    supplier.is_archived = archived
    supplier.updated_by = by
    supplier.save(update_fields=["is_archived", "updated_by", "updated_at"])
    with scope(business=supplier.business):
        audit.record(supplier.business, by, action, target=supplier, label=supplier.name)
    return supplier


def _plain(value):
    if value is None or isinstance(value, bool | int | str):
        return value
    if hasattr(value, "as_e164"):  # a phone number
        return value.as_e164
    return str(value)
