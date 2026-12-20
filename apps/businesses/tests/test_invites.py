"""Invite links: making, opening, joining, and every way a link stops working."""

from datetime import timedelta
from urllib.parse import unquote

import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from django_scopes import scope, scopes_disabled

from apps.accounts.models import User
from apps.accounts.tests.factories import TEST_PASSWORD, UserFactory
from apps.businesses import invites, services
from apps.businesses.middleware import SESSION_KEY
from apps.businesses.models import AuditEvent, Invite, Membership
from apps.businesses.permissions import SystemRole

pytestmark = pytest.mark.django_db

PHONE = "+919812300050"


@pytest.fixture
def staff_invite(business, owner):
    role = services.system_role(business, SystemRole.STAFF)
    return invites.make_invite(
        business=business, role=role, name="Ravi Patel", phone=PHONE, by=owner
    )


def url(token):
    return reverse("businesses:invite", args=[token])


def test_only_the_hash_is_stored(staff_invite):
    invite, token = staff_invite
    assert len(token) >= 40
    assert invite.token_hash != token
    assert invites.find_invite(token) == invite
    assert invites.find_invite(token + "x") is None


def test_a_new_person_joins_with_a_password_and_language(client, business, staff_invite):
    invite, token = staff_invite
    html = client.get(url(token)).content.decode()
    assert 'value="Ravi Patel"' in html  # name filled in from the invite

    response = client.post(
        url(token), {"full_name": "Ravi Patel", "password": "kirana-store-42", "language": "gu"}
    )
    assert response.status_code == 302
    assert response.cookies[settings.LANGUAGE_COOKIE_NAME].value == "gu"
    user = User.objects.get(phone=PHONE)
    assert user.preferred_language == "gu"
    assert client.session[SESSION_KEY] == str(business.public_id)
    with scopes_disabled():
        membership = Membership.objects.get(user=user)
        assert membership.role.system_key == SystemRole.STAFF
        invite.refresh_from_db()
    assert invite.accepted_by == user
    assert client.get(reverse("core:home")).status_code == 200


def test_a_used_link_stops_working(client, staff_invite):
    _, token = staff_invite
    client.post(url(token), {"full_name": "Ravi", "password": "kirana-store-42", "language": "en"})
    response = client.get(url(token))
    assert response.status_code == 410
    assert "already been used" in response.content.decode()


def test_expired_and_cancelled_links(client, business, owner, staff_invite):
    invite, token = staff_invite
    with scopes_disabled():
        Invite.objects.filter(pk=invite.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert "expired" in client.get(url(token)).content.decode()

    role = services.system_role(business, SystemRole.STAFF)
    second, token2 = invites.make_invite(
        business=business, role=role, name="Sita", phone="+919812300051", by=owner
    )
    invites.revoke(invite=second, by=owner)
    response = client.get(url(token2))
    assert response.status_code == 410
    assert "cancelled" in response.content.decode()


def test_unknown_link(client):
    response = client.get(url("made-up"))
    assert response.status_code == 404
    assert "doesn" in response.content.decode()


def test_a_weak_password_is_refused(client, staff_invite):
    _, token = staff_invite
    response = client.post(
        url(token), {"full_name": "Ravi", "password": "12345678", "language": "en"}
    )
    assert response.status_code == 200
    assert not User.objects.filter(phone=PHONE).exists()


def test_existing_account_signs_in_then_confirms(client, business, staff_invite):
    _, token = staff_invite
    existing = UserFactory(phone=PHONE)
    html = client.get(url(token)).content.decode()
    assert "already have an account" in html

    client.post("/sign-in/", {"username": PHONE, "password": TEST_PASSWORD})
    assert "Join" in client.get(url(token)).content.decode()
    assert client.post(url(token)).status_code == 302
    with scopes_disabled():
        assert Membership.objects.filter(user=existing, business=business).exists()


def test_someone_else_signed_in_cannot_use_it(user_client, user, business, staff_invite):
    _, token = staff_invite
    html = user_client.get(url(token)).content.decode()
    assert "signed in with another number" in html
    user_client.post(url(token))
    with scopes_disabled():
        assert not Membership.objects.filter(user=user, business=business).exists()


def test_accepting_twice_fails(staff_invite):
    invite, _ = staff_invite
    user = UserFactory(phone=PHONE)
    invites.accept(invite=invite, user=user)
    with pytest.raises(ValidationError):
        invites.accept(invite=invite, user=user)


def test_pending_invites_count_towards_the_member_limit(business, owner):
    business.max_members = 2
    business.save()
    role = services.system_role(business, SystemRole.STAFF)
    invites.make_invite(business=business, role=role, name="A", phone="+919812300052", by=owner)
    with pytest.raises(ValidationError) as error:
        invites.make_invite(business=business, role=role, name="B", phone="+919812300053", by=owner)
    assert error.value.code == "member_limit"


def test_whatsapp_message_is_in_the_business_language(business, staff_invite):
    invite, token = staff_invite
    business.default_language = "hi"
    business.save()
    link = f"https://karobar.example/invite/{token}/"
    wa = invites.whatsapp_url(invite, link)
    assert wa.startswith("https://wa.me/919812300050?text=")
    text = unquote(wa.split("text=")[1])
    assert link in text
    assert "Ravi Patel" in text
    assert "न्योता" in text  # Hindi draft, not English


def test_invites_are_audited(business, staff_invite):
    invite, _ = staff_invite
    invites.accept(invite=invite, user=UserFactory(phone=PHONE, full_name="Ravi Patel"))
    with scope(business=business):
        actions = list(AuditEvent.objects.for_business(business).values_list("action", flat=True))
    assert "invite.created" in actions
    assert "invite.accepted" in actions


def test_a_new_invite_for_the_same_number_replaces_the_old_one(business, owner, staff_invite):
    old, _old_token = staff_invite
    role = services.system_role(business, SystemRole.MANAGER)
    new, _new_token = invites.make_invite(
        business=business, role=role, name="Ravi Patel", phone=PHONE, by=owner
    )
    old.refresh_from_db()
    assert old.status == Invite.Status.REVOKED
    assert new.is_usable
    with scopes_disabled():
        assert AuditEvent.objects.filter(business=business, action="invite.revoked").exists()


def test_cannot_invite_someone_already_in_the_team(business, owner):
    role = services.system_role(business, SystemRole.STAFF)
    with pytest.raises(ValidationError) as error:
        invites.make_invite(business=business, role=role, name="Me", phone=owner.phone, by=owner)
    assert error.value.code == "already_member"
