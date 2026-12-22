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

from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from django_scopes import scope, scopes_disabled

from apps.accounts import tokens

from . import audit
from .models import Business, Invite, Membership, Role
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
    # Its "Main" location and standard units (Phase 3). An explicit call, not a signal,
    # so the whole setup of a new business reads top to bottom here.
    from apps.inventory.services import prepare_business  # inventory imports businesses

    prepare_business(business, by=created_by)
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
    if role.pk == membership.role_id:
        return membership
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


@transaction.atomic
def reactivate_member(*, membership: Membership, by) -> Membership:
    """Turn someone back on, with the role they had. Counts against the team size, like
    invites do."""
    if membership.is_active:
        return membership
    business = membership.business
    with scope(business=business):
        # Lock the business row so two owners can't both use the last free place.
        Business.objects.select_for_update().get(pk=business.pk)
        if people_counted(business) >= business.max_members:
            raise ValidationError(
                _(
                    "This business can have %(limit)s people, counting invites not yet "
                    "used. Cancel an invite or turn someone off first."
                )
                % {"limit": business.max_members},
                code="member_limit",
            )
        check_role_belongs(business, membership.role)
        membership.is_active = True
        membership.updated_by = by
        membership.save(update_fields=["is_active", "updated_by", "updated_at"])
        audit.record(
            business, by, "member.reactivated", target=membership, label=_name(membership.user)
        )
    return membership


def people_counted(business: Business) -> int:
    """Active people plus invites still waiting: what the team size limit counts."""
    with scope(business=business):
        return (
            Membership.objects.for_business(business).filter(is_active=True).count()
            + Invite.objects.for_business(business)
            .filter(accepted_at=None, revoked_at=None, expires_at__gt=timezone.now())
            .count()
        )


def sign_in_link_refusal(membership: Membership) -> str | None:
    """Why an owner may not make a new-password link for this person, or None.

    The link sets the password of the person's whole account, not just their place in
    this business. So it's only for people whose account belongs to this business
    alone: an owner of business B must never be able to take over someone's account in
    business A. Owners and operator staff reset their own passwords.
    """
    user = membership.user
    if not membership.is_active:
        return _("Turn them back on first.")
    if membership.role.is_owner:
        return _("Owners choose a new password themselves, with “Forgot your password?”.")
    if user.is_staff or user.is_superuser:
        return _("Only %(product)s support can reset this account.") % {
            "product": settings.PRODUCT_NAME
        }
    # The one look across businesses here: is this account used anywhere else?
    with scopes_disabled():
        elsewhere = (
            Membership.objects.filter(user=user).exclude(business=membership.business).exists()
        )
    if elsewhere:
        return _(
            "%(name)s also belongs to another business, so only they or %(product)s support "
            "can change their password."
        ) % {"name": user.full_name, "product": settings.PRODUCT_NAME}
    return None


@transaction.atomic
def make_sign_in_link(*, membership: Membership, by) -> dict[str, str]:
    """For someone who forgot their password and has no email: the owner sends them this
    link on WhatsApp. Returns the URL arguments for accounts:new_password."""
    refusal = sign_in_link_refusal(membership)
    if refusal:
        raise ValidationError(refusal, code="not_allowed")
    with scope(business=membership.business):
        audit.record(
            membership.business,
            by,
            "member.setup_link",
            target=membership,
            label=_name(membership.user),
        )
    return tokens.link_parts(membership.user)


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
    """A value as the Activity log can store it (JSON): phone numbers and amounts
    become text."""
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


@transaction.atomic
def set_stock_rules(*, business: Business, by, allow_negative_stock: bool) -> Business:
    """The stock rule on the Settings page: may stock go below zero? (brief 8.3)"""
    if business.allow_negative_stock == allow_negative_stock:
        return business
    business.allow_negative_stock = allow_negative_stock
    business.save(update_fields=["allow_negative_stock"])
    with scope(business=business):
        audit.record(
            business,
            by,
            "business.updated",
            target=business,
            label=business.name,
            changes={"allow_negative_stock": [not allow_negative_stock, allow_negative_stock]},
        )
    return business


PURCHASE_FIELDS = (
    "po_prefix",
    "grn_prefix",
    "po_approval_limit",
    "allow_over_receiving",
    "round_off_totals",
    "po_terms",
)


@transaction.atomic
def set_purchase_rules(*, business: Business, by, **fields) -> Business:
    """The "Purchase orders" part of Settings: number prefixes, approval limit,
    over-receiving, round-off and default terms (brief 8.9)."""
    unknown = set(fields) - set(PURCHASE_FIELDS)
    if unknown:
        raise ValueError(f"Can't change {sorted(unknown)} here.")
    business = Business.objects.select_for_update().get(pk=business.pk)
    if fields.get("po_approval_limit") is not None:
        fields["po_approval_limit"] = Decimal(fields["po_approval_limit"]).quantize(Decimal("0.01"))
    before = {name: getattr(business, name) for name in fields}
    for name, value in fields.items():
        setattr(business, name, value)
    business.full_clean()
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
