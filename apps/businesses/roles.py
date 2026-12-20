"""Business rules for roles (the Roles page). Views call these; they never save a Role.

- The four system roles (Owner, Manager, Staff, Accountant) can't be changed: everyone
  knows what they mean, and the Owner must always be able to do everything.
- Custom roles get any permissions except the owner-only ones (team, settings, log).
- Roles are archived, never deleted: memberships, invites and the Activity log point at
  them. A role someone has, or an invite is waiting with, can't be archived.
- Permission changes apply at once: a view asks membership.role.has_perm() on every
  request, so there's nothing to update on the people who have the role.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django_scopes import scope

from . import audit
from .models import Invite, Membership, Role
from .permissions import ASSIGNABLE, SystemRole


def _check(business, name: str, codes, role=None) -> tuple[str, list[str]]:
    name = " ".join(name.split())
    if not name:
        raise ValidationError({"name": _("Enter a name for the role")})
    if name.casefold() in _system_names():
        raise ValidationError(
            {"name": _("“%(name)s” is already a role every business has.") % {"name": name}}
        )
    taken = Role.objects.for_business(business).filter(system_key="", name__iexact=name)
    if role is not None:
        taken = taken.exclude(pk=role.pk)
    if taken.exists():
        raise ValidationError({"name": _("A role with this name already exists.")})
    codes = sorted(set(codes))
    if set(codes) - ASSIGNABLE:
        raise ValidationError({"permissions": _("Only the Owner can manage the team.")})
    return name, codes


def _system_names() -> set[str]:
    """The system roles' names in every language, so nobody makes a second "Manager"."""
    names = set()
    for code in ("en", "gu", "hi"):
        with translation.override(code):
            names |= {str(label).casefold() for label in SystemRole.LABELS.values()}
    return names


@transaction.atomic
def create_role(*, business, name: str, permissions, by) -> Role:
    with scope(business=business):
        name, codes = _check(business, name, permissions)
        role = Role.objects.create(business=business, name=name, permissions=codes, created_by=by)
        audit.record(
            business, by, "role.created", target=role, label=name, changes={"added": [None, codes]}
        )
    return role


@transaction.atomic
def update_role(*, role: Role, name: str, permissions, by) -> Role:
    if role.system_key:
        raise ValidationError(_("The standard roles can't be changed."), code="system_role")
    business = role.business
    with scope(business=business):
        name, codes = _check(business, name, permissions, role=role)
        changes = {}
        if name != role.name:
            changes["role_name"] = [role.name, name]
        added = sorted(set(codes) - set(role.permissions))
        removed = sorted(set(role.permissions) - set(codes))
        if added:
            changes["added"] = [None, added]
        if removed:
            changes["removed"] = [None, removed]
        if not changes:
            return role
        role.name, role.permissions, role.updated_by = name, codes, by
        role.save(update_fields=["name", "permissions", "updated_by", "updated_at"])
        audit.record(business, by, "role.updated", target=role, label=name, changes=changes)
    return role


def people_with(role: Role) -> int:
    with scope(business=role.business):
        return (
            Membership.objects.for_business(role.business).filter(role=role, is_active=True).count()
        )


def _waiting_invites(role: Role) -> int:
    with scope(business=role.business):
        return (
            Invite.objects.for_business(role.business)
            .filter(role=role, accepted_at=None, revoked_at=None, expires_at__gt=timezone.now())
            .count()
        )


@transaction.atomic
def archive_role(*, role: Role, by) -> Role:
    if role.system_key:
        raise ValidationError(_("The standard roles can't be archived."), code="system_role")
    # Lock the role so nobody is given it while we check.
    role = Role._base_manager.select_for_update().get(pk=role.pk)
    if people_with(role) or _waiting_invites(role):
        raise ValidationError(
            _(
                "People have this role, or an invite with it is waiting. Give them another "
                "role, or cancel the invite, first."
            ),
            code="in_use",
        )
    if not role.is_archived:
        role.is_archived, role.updated_by = True, by
        role.save(update_fields=["is_archived", "updated_by", "updated_at"])
        with scope(business=role.business):
            audit.record(role.business, by, "role.archived", target=role, label=role.name)
    return role


@transaction.atomic
def restore_role(*, role: Role, by) -> Role:
    if role.is_archived:
        role.is_archived, role.updated_by = False, by
        role.save(update_fields=["is_archived", "updated_by", "updated_at"])
        with scope(business=role.business):
            audit.record(role.business, by, "role.restored", target=role, label=role.name)
    return role
