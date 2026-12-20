"""Business rules for businesses, roles and memberships.

Views call these functions; they never change these models directly. Each function
runs in one database transaction (`transaction.atomic`): either every change in it is
saved, or none is.

The rule that needs care: **a business always has at least one active Owner**. Two
owners could each try to remove the other at the same moment; each check would see
"there's another owner" and both would succeed, leaving none. So the check locks the
business's owner rows first (`select_for_update()`): the second request waits until
the first has finished, then sees the real count.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _
from django_scopes import scope

from . import audit
from .models import Business, Membership, Role
from .permissions import DEFAULT_PERMISSIONS, SystemRole


@transaction.atomic
def create_business(*, name: str, created_by=None, **fields) -> Business:
    """Create a business and its four system roles."""
    business = Business(name=name, created_by=created_by, **fields)
    business.full_clean()
    business.save()
    for key in (SystemRole.OWNER, SystemRole.MANAGER, SystemRole.STAFF, SystemRole.ACCOUNTANT):
        Role.objects.create(
            business=business,
            system_key=key,
            permissions=sorted(DEFAULT_PERMISSIONS[key]),
            created_by=created_by,
        )
    audit.record(business, created_by, "business.created", target=business, label=business.name)
    return business


def system_role(business: Business, key: str) -> Role:
    with scope(business=business):
        return Role.objects.for_business(business).get(system_key=key)


@transaction.atomic
def add_member(*, business: Business, user, role: Role, invited_by=None) -> Membership:
    """Add a person to a business. Reactivates them if they were deactivated before."""
    check_role_belongs(business, role)
    with scope(business=business):
        membership = Membership.objects.for_business(business).filter(user=user).first()
        if membership:
            membership.role = role
            membership.is_active = True
            membership.updated_by = invited_by
            membership.save(update_fields=["role", "is_active", "updated_by", "updated_at"])
            audit.record(
                business, invited_by, "member.reactivated", target=membership, label=_name(user)
            )
            return membership
        active = Membership.objects.for_business(business).filter(is_active=True).count()
        if active >= business.max_members:
            raise ValidationError(
                _("This business can have %(limit)s people. Deactivate someone first.")
                % {"limit": business.max_members},
                code="member_limit",
            )
        membership = Membership.objects.create(
            business=business, user=user, role=role, invited_by=invited_by, created_by=invited_by
        )
        audit.record(
            business,
            invited_by,
            "member.added",
            target=membership,
            label=_name(user),
            changes={"role": [None, _role_ref(role)]},
        )
        return membership


@transaction.atomic
def change_role(*, membership: Membership, role: Role, by) -> Membership:
    check_role_belongs(membership.business, role)
    if membership.role.is_owner and not role.is_owner:
        _ensure_another_active_owner(membership)
    before = _role_ref(membership.role)
    membership.role = role
    membership.updated_by = by
    membership.save(update_fields=["role", "updated_by", "updated_at"])
    with scope(business=membership.business):
        audit.record(
            membership.business,
            by,
            "member.role_changed",
            target=membership,
            label=_name(membership.user),
            changes={"role": [before, _role_ref(role)]},
        )
    return membership


@transaction.atomic
def deactivate_member(*, membership: Membership, by) -> Membership:
    """Deactivate, never delete: their history (orders, stock entries) keeps their name."""
    if membership.role.is_owner:
        _ensure_another_active_owner(membership)
    membership.is_active = False
    membership.updated_by = by
    membership.save(update_fields=["is_active", "updated_by", "updated_at"])
    with scope(business=membership.business):
        audit.record(
            membership.business,
            by,
            "member.deactivated",
            target=membership,
            label=_name(membership.user),
        )
    return membership


def _name(user) -> str:
    return user.full_name or str(user.phone)


def _role_ref(role: Role) -> str:
    """How the audit log stores a role: the system key ("owner"), shown translated later,
    or a custom role's name."""
    return role.system_key or role.name


def check_role_belongs(business: Business, role: Role) -> None:
    if role.business_id != business.pk or role.is_archived:
        raise ValidationError(_("Choose one of this business's roles."), code="wrong_role")


def _ensure_another_active_owner(membership: Membership) -> None:
    business = membership.business
    with scope(business=business):
        # Lock every active owner row of this business until our transaction ends.
        owners = list(
            Membership.objects.for_business(business)
            .select_for_update(of=("self",))
            .filter(is_active=True, role__system_key=SystemRole.OWNER)
            .values_list("pk", flat=True)
        )
    if [pk for pk in owners if pk != membership.pk]:
        return
    raise ValidationError(
        _("A business needs at least one Owner. Make someone else an Owner first."),
        code="last_owner",
    )


# Fields the owner may change on the Business details page (and in the setup wizard).
DETAIL_FIELDS = (
    "name",
    "legal_name",
    "gst_registered",
    "gstin",
    "state",
    "city",
    "address",
    "pin_code",
    "phone",
    "email",
    "default_language",
)


@transaction.atomic
def update_business(*, business: Business, by, **fields) -> Business:
    """Change the business's details. Checks them all (GSTIN against the state, PIN
    code) before saving, and records what changed in the Activity log."""
    unknown = set(fields) - set(DETAIL_FIELDS)
    if unknown:
        raise ValueError(f"Can't change {sorted(unknown)} here.")
    before = {name: getattr(business, name) for name in fields}
    for name, value in fields.items():
        setattr(business, name, value)
    business.full_clean()  # runs Business.clean(): GSTIN format, checksum and state
    changes = {
        name: [_plain(before[name]), _plain(getattr(business, name))]
        for name in fields
        if before[name] != getattr(business, name)
    }
    if changes:
        business.save(update_fields=list(changes))
        with scope(business=business):
            audit.record(
                business,
                by,
                "business.updated",
                target=business,
                label=business.name,
                changes=changes,
            )
    return business


def _plain(value):
    """A value as the Activity log can store it (JSON): phone numbers become text."""
    if value is None or isinstance(value, bool | int | str):
        return value
    return str(value)


@transaction.atomic
def set_status(*, business: Business, status: str, by) -> Business:
    """Pause a business (nobody can open it; nothing is deleted) or turn it back on."""
    if status not in (Business.Status.ACTIVE, Business.Status.SUSPENDED):
        raise ValueError(f"Can't set status {status!r} here.")
    if business.status == status:
        return business
    business.status = status
    business.save(update_fields=["status"])
    action = "business.suspended" if status == Business.Status.SUSPENDED else "business.reactivated"
    with scope(business=business):
        audit.record(business, by, action, target=business, label=business.name)
    return business


@transaction.atomic
def set_member_limit(*, business: Business, limit: int, by) -> Business:
    with scope(business=business):
        active = Membership.objects.for_business(business).filter(is_active=True).count()
        if limit < max(active, 1):
            raise ValidationError(
                _("This business already has %(count)s active people. The limit can't be lower.")
                % {"count": active},
                code="below_active",
            )
        before = business.max_members
        business.max_members = limit
        business.save(update_fields=["max_members"])
        audit.record(
            business,
            by,
            "business.member_limit",
            target=business,
            label=business.name,
            changes={"max_members": [before, limit]},
        )
    return business
