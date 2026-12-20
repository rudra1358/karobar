"""Two-step sign-in: set-up, the code step, recovery codes, staff and admin rules."""

import re

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from django_otp.plugins.otp_static.models import StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from apps.accounts import two_factor
from apps.accounts.tests.factories import (
    TEST_PASSWORD,
    UserFactory,
    current_code,
    give_two_factor,
    sign_in_verified,
)

pytestmark = pytest.mark.django_db

SETUP = "/account/two-factor/"
VERIFY = "/sign-in/code/"


# --- Setting it up ---------------------------------------------------------------------


def test_setup_shows_a_qr_code_and_the_key(owner_client):
    html = owner_client.get(SETUP).content.decode()
    assert "<svg" in html
    assert 'role="img"' in html
    assert re.search(r'class="setup-key"[^>]*>([A-Z2-7]{4} ){3,}', html)


def test_setup_with_the_right_code_turns_it_on_and_shows_10_codes(owner_client, owner):
    owner_client.get(SETUP)
    device = two_factor.pending_device(owner)
    response = owner_client.post(SETUP, {"code": current_code(device)})
    html = response.content.decode()
    assert "Save your recovery codes" in html
    assert len(re.findall(r"<li>[a-z2-9]{4}-[a-z2-9]{4}</li>", html)) == 10
    owner.refresh_from_db()
    assert owner.two_factor_enabled
    # This session counts as verified straight away.
    assert owner_client.get(reverse("core:home")).status_code == 200


def test_setup_with_a_wrong_code_explains(owner_client, owner):
    owner_client.get(SETUP)
    html = owner_client.post(SETUP, {"code": "000000"}).content.decode()
    assert "didn&#x27;t work" in html or "didn't work" in html
    owner.refresh_from_db()
    assert not owner.two_factor_enabled


def test_setup_page_says_it_is_on(owner_client, owner):
    sign_in_verified(owner_client, owner)
    two_factor.new_recovery_codes(owner)
    html = owner_client.get(SETUP).content.decode()
    assert "10 recovery codes left" in html


# --- Signing in with it -------------------------------------------------------------------


def test_sign_in_asks_for_the_code_then_goes_on(client, owner):
    device = give_two_factor(owner)
    response = client.post(
        "/sign-in/", {"username": str(owner.phone), "password": TEST_PASSWORD, "next": "/more/"}
    )
    assert response["Location"] == f"{VERIFY}?next=%2Fmore%2F"
    # Every other page sends them to the code page too.
    assert client.get(reverse("core:home"))["Location"].startswith(VERIFY)
    response = client.post(VERIFY, {"code": current_code(device), "next": "/more/"})
    assert response["Location"] == "/more/"
    assert client.get(reverse("core:more")).status_code == 200


def test_a_wrong_code_is_refused(client, owner):
    give_two_factor(owner)
    client.force_login(owner)
    response = client.post(VERIFY, {"code": "123456"})
    assert response.status_code == 200
    assert client.get(reverse("core:home"))["Location"].startswith(VERIFY)


def test_a_recovery_code_works_once(client, owner):
    give_two_factor(owner)
    codes = two_factor.new_recovery_codes(owner)
    client.force_login(owner)
    assert client.post(VERIFY, {"code": codes[0].upper()}).status_code == 302
    assert StaticToken.objects.filter(device__user=owner).count() == 9

    second = Client()
    second.force_login(owner)
    assert second.post(VERIFY, {"code": codes[0]}).status_code == 200  # used up


def test_sign_out_and_language_work_before_the_code(client, owner):
    give_two_factor(owner)
    client.force_login(owner)
    assert (
        client.post(reverse("set_language"), {"language": "gu", "next": VERIFY}).status_code == 302
    )
    assert client.post(reverse("accounts:logout"))["Location"] == "/sign-in/"


def test_too_many_wrong_codes_are_rate_limited(client, owner):
    give_two_factor(owner)
    client.force_login(owner)
    for _ in range(10):
        client.post(VERIFY, {"code": "000000"})
    assert client.post(VERIFY, {"code": "000000"}).status_code == 429


def test_a_stolen_password_cannot_replace_the_app(client, owner):
    give_two_factor(owner)
    client.force_login(owner)  # password typed, no code
    assert client.get(SETUP)["Location"].startswith(VERIFY)


def test_people_without_2fa_skip_the_code_page(owner_client):
    assert owner_client.get(VERIFY)["Location"] == "/"


# --- Staff and the admin ---------------------------------------------------------------------


def test_staff_without_2fa_are_sent_to_set_it_up(client):
    client.force_login(UserFactory(is_staff=True))
    response = client.get("/styleguide/")
    assert response["Location"] == f"{SETUP}?next=%2Fstyleguide%2F"


def test_verified_staff_can_open_operator_pages(client):
    sign_in_verified(client, UserFactory(is_staff=True))
    assert client.get("/styleguide/").status_code == 200


def test_admin_uses_our_sign_in_and_needs_2fa(client):
    response = client.get("/admin/", follow=True)
    assert response.redirect_chain[-1][0].startswith("/sign-in/")

    staff = UserFactory(is_staff=True, is_superuser=True)
    client.force_login(staff)
    response = client.get("/admin/", follow=True)
    assert response.redirect_chain[-1][0].startswith(SETUP)

    sign_in_verified(client, staff)
    assert client.get("/admin/").status_code == 200


def test_admin_is_hidden_from_non_staff(user_client):
    response = user_client.get("/admin/", follow=True)
    assert response.status_code == 404


# --- Resetting it --------------------------------------------------------------------------


def test_reset_2fa_command(owner):
    give_two_factor(owner)
    two_factor.new_recovery_codes(owner)
    device_client = Client()
    sign_in_verified(device_client, owner)

    call_command("reset_2fa", str(owner.phone))

    owner.refresh_from_db()
    assert not owner.two_factor_enabled
    assert not TOTPDevice.objects.filter(user=owner).exists()
    assert not StaticToken.objects.filter(device__user=owner).exists()
    assert device_client.get(reverse("core:home")).status_code == 302  # signed out
