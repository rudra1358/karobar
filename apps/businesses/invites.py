"""Invite links: how people join a business (D-009, D-017: no SMS, links go by WhatsApp).

    make_invite()   the owner (or the operator, for a new business's first owner) makes a
                    link for a name, mobile number and role; it's shown once, to share
    find_invite()   the link is opened: find the invite from the token in the URL
    accept()        the person (new or existing account) joins the business
    revoke()        the owner cancels a link that hasn't been used

Tokens: 32 random bytes from `secrets`, about 43 characters in the URL. Only the SHA-256
hash is saved. Looking an invite up by its hash is the one tenant query made before we
know the business, so it uses scopes_disabled(); the token itself is the proof.
"""

import hashlib
import secrets
from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django_scopes import scope, scopes_disabled

from . import audit, services
from .models import Invite, Membership

INVITE_VALID_FOR = timedelta(days=7)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@transaction.atomic
def make_invite(*, business, role, name: str, phone, by) -> tuple[Invite, str]:
    """Create an invite; returns it and the token (put it in the link, then forget it)."""
    services.check_role_belongs(business, role)
    with scope(business=business):
        if (
            Membership.objects.for_business(business)
            .filter(user__phone=phone, is_active=True)
            .exists()
        ):
            raise ValidationError(
                _("Someone with this mobile number is already in the team."),
                code="already_member",
            )
        # A new invite for the same number replaces the old one (its link was lost, or
        # the role was wrong): the old link stops working.
        for old in (
            Invite.objects.for_business(business)
            .select_for_update(of=("self",))
            .filter(phone=phone, accepted_at=None, revoked_at=None, expires_at__gt=timezone.now())
        ):
            revoke(invite=old, by=by)
        taken = (
            Membership.objects.for_business(business).filter(is_active=True).count()
            + Invite.objects.for_business(business)
            .filter(accepted_at=None, revoked_at=None, expires_at__gt=timezone.now())
            .count()
        )
        if taken >= business.max_members:
            raise ValidationError(
                _(
                    "This business can have %(limit)s people, counting invites not yet "
                    "used. Cancel an invite or turn someone off first."
                )
                % {"limit": business.max_members},
                code="member_limit",
            )
        token = secrets.token_urlsafe(32)
        invite = Invite(
            business=business,
            role=role,
            name=name,
            phone=phone,
            token_hash=_hash(token),
            expires_at=timezone.now() + INVITE_VALID_FOR,
            created_by=by,
        )
        invite.full_clean()
        invite.save()
        audit.record(business, by, "invite.created", target=invite, label=name)
    return invite, token


def find_invite(token: str) -> Invite | None:
    if not token or len(token) > 100:
        return None
    with scopes_disabled():
        return (
            Invite.objects.select_related("business", "role")
            .filter(token_hash=_hash(token))
            .first()
        )


@transaction.atomic
def accept(*, invite: Invite, user) -> Membership:
    """`user` joins the invite's business with its role. The invite is locked first, so
    two people opening the link at the same moment can't both use it."""
    with scopes_disabled():
        invite = Invite.objects.select_for_update(of=("self",)).get(pk=invite.pk)
    if not invite.is_usable:
        raise ValidationError(_("This invite link can't be used any more."), code="unusable")
    if user.phone != invite.phone:
        raise ValidationError(_("This invite is for a different mobile number."), code="phone")
    business = invite.business
    with scope(business=business):
        membership = services.add_member(
            business=business, user=user, role=invite.role, invited_by=invite.created_by
        )
        invite.accepted_at = timezone.now()
        invite.accepted_by = user
        invite.save(update_fields=["accepted_at", "accepted_by", "updated_at"])
        audit.record(business, user, "invite.accepted", target=invite, label=user.full_name)
    return membership


@transaction.atomic
def revoke(*, invite: Invite, by) -> Invite:
    if invite.accepted_at is None and invite.revoked_at is None:
        invite.revoked_at = timezone.now()
        invite.updated_by = by
        invite.save(update_fields=["revoked_at", "updated_by", "updated_at"])
        with scope(business=invite.business):
            audit.record(invite.business, by, "invite.revoked", target=invite, label=invite.name)
    return invite


def link(request, token: str) -> str:
    return request.build_absolute_uri(reverse("businesses:invite", args=[token]))


def whatsapp_url(invite: Invite, url: str) -> str:
    """A wa.me link that opens WhatsApp with a ready message, in the business's language."""
    with translation.override(invite.business.default_language):
        text = _(
            "Hello %(name)s, you are invited to join %(business)s on %(product)s. "
            "Open this link within 7 days to join: %(url)s"
        ) % {
            "name": invite.name,
            "business": invite.business.name,
            "product": settings.PRODUCT_NAME,
            "url": url,
        }
    digits = invite.phone.as_e164.lstrip("+")
    return f"https://wa.me/{digits}?text={quote(text)}"


@transaction.atomic
def accept_as_new_user(*, invite: Invite, full_name: str, password: str, language: str):
    """Create the account for the invite's mobile number, then join. All or nothing: if
    joining fails, no account is left behind."""
    from apps.accounts.models import User

    user = User.objects.create_user(
        phone=invite.phone, password=password, full_name=full_name, preferred_language=language
    )
    membership = accept(invite=invite, user=user)
    return user, membership
