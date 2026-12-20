"""Forgotten passwords: the email link for owners, and the sign-in link an owner makes for
staff on the Team page. Both end on the same "Choose a new password" page."""

import re

import pytest
from django.core import mail
from django.urls import reverse
from django_scopes import scopes_disabled

from apps.accounts import services as account_services
from apps.accounts.models import User
from apps.accounts.tests.factories import TEST_PASSWORD, UserFactory
from apps.accounts.tokens import link_parts
from apps.businesses import services
from apps.businesses.models import AuditEvent
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member

pytestmark = pytest.mark.django_db

FORGOT = reverse("accounts:forgot_password")
NEW_PASSWORD = "mango-season-2027"


def link_for(user) -> str:
    return reverse("accounts:new_password", kwargs=link_parts(user))


def set_password_through(client, link: str, password=NEW_PASSWORD):
    """Open the link (Django moves the token into the session and redirects), then
    choose the password."""
    response = client.get(link)
    assert response.status_code == 302
    assert response.url.endswith("/set-password/")
    assert client.get(response.url).context["validlink"]
    return client.post(response.url, {"new_password": password})


# --- Forgot your password? (email) -----------------------------------------------------------


def test_forgot_password_emails_a_link(client):
    user = UserFactory(email="asha@example.com", full_name="Asha Mehta")
    response = client.post(FORGOT, {"email": "ASHA@example.com"})
    assert response.status_code == 200
    assert response.context["sent"]
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.to == ["asha@example.com"]
    assert "Asha Mehta" in message.body
    path = re.search(r"http://testserver(/sign-in/new-password/\S+/)", message.body).group(1)

    response = set_password_through(client, path)
    assert response.url == reverse("core:home")
    user.refresh_from_db()
    assert user.check_password(NEW_PASSWORD)


def test_unknown_email_gets_the_same_answer_and_no_email(client):
    response = client.post(FORGOT, {"email": "nobody@example.com"})
    assert response.status_code == 200
    assert response.context["sent"]
    assert mail.outbox == []


def test_forgot_password_is_rate_limited(client):
    for _ in range(5):
        client.post(FORGOT, {"email": "nobody@example.com"})
    assert client.post(FORGOT, {"email": "nobody@example.com"}).status_code == 429


# --- The link ----------------------------------------------------------------------------------


def test_the_link_works_once(client):
    user = UserFactory()
    link = link_for(user)
    set_password_through(client, link)
    client.logout()
    response = client.get(link)
    assert response.status_code == 200
    assert not response.context["validlink"]
    assert "This link doesn" in response.content.decode()


def test_a_weak_password_is_refused(client):
    user = UserFactory()
    response = set_password_through(client, link_for(user), password="12345678")
    assert response.status_code == 200
    assert "new_password" in response.context["form"].errors
    user.refresh_from_db()
    assert user.check_password(TEST_PASSWORD)


def test_signing_in_makes_old_links_stop_working(client):
    user = UserFactory()
    link = link_for(user)
    client.post(reverse("accounts:login"), {"username": str(user.phone), "password": TEST_PASSWORD})
    client.logout()
    assert not client.get(link, follow=True).context["validlink"]


def test_log_out_other_devices_makes_old_links_stop_working(client):
    user = UserFactory()
    link = link_for(user)
    account_services.log_out_other_devices(user)
    assert not client.get(link, follow=True).context["validlink"]


def test_a_new_password_signs_out_other_devices(client):
    user = UserFactory()
    other_device = type(client)()
    other_device.force_login(user)
    set_password_through(client, link_for(user))
    response = other_device.get(reverse("core:home"))
    assert response.status_code == 302
    assert response.url.startswith(reverse("accounts:login"))


# --- Sign-in links from the Team page -----------------------------------------------------------


@pytest.fixture
def staff(business):
    return make_member(business, SystemRole.STAFF, full_name="Ravi Patel")


def make_link(owner_client, membership):
    return owner_client.post(reverse("businesses:team_sign_in_link", args=[membership.public_id]))


def test_owner_makes_a_sign_in_link_for_staff(owner_client, client, business, staff):
    response = make_link(owner_client, staff)
    assert response.status_code == 200
    link = response.context["link"]
    assert link.startswith("http://testserver/sign-in/new-password/")
    digits = staff.user.phone.as_e164.lstrip("+")
    assert response.context["whatsapp"].startswith(f"https://wa.me/{digits}?text=")
    with scopes_disabled():
        assert AuditEvent.objects.filter(business=business, action="member.setup_link").exists()

    set_password_through(client, link.removeprefix("http://testserver"))
    assert User.objects.get(pk=staff.user.pk).check_password(NEW_PASSWORD)


@pytest.mark.parametrize("case", ["owner", "other_business", "turned_off"])
def test_sign_in_links_are_refused_where_they_could_take_over_an_account(
    owner_client, business, owner, case
):
    if case == "owner":
        target = make_member(business, SystemRole.OWNER)
    elif case == "other_business":
        target = make_member(business, SystemRole.STAFF)
        make_member(make_business("Other Traders"), SystemRole.OWNER, user=target.user)
    else:
        target = make_member(business, SystemRole.STAFF)
        services.deactivate_member(membership=target, by=owner)
    assert services.sign_in_link_refusal(target)
    response = make_link(owner_client, target)
    assert response.status_code == 302
    assert response.url == reverse("businesses:team_member", args=[target.public_id])
    with scopes_disabled():
        assert not AuditEvent.objects.filter(action="member.setup_link").exists()
