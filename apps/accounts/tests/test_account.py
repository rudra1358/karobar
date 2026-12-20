"""The Account page: your details, password, two-step sign-in and other devices."""

import pytest
from django.conf import settings
from django.test import Client
from django.urls import reverse
from django.utils import translation

from apps.accounts import two_factor
from apps.accounts.models import User
from apps.accounts.tests.factories import (
    TEST_PASSWORD,
    UserFactory,
    give_two_factor,
    sign_in_verified,
)

pytestmark = pytest.mark.django_db

ACCOUNT = reverse("accounts:account")


def test_save_your_details(user_client, user):
    response = user_client.post(
        ACCOUNT,
        {"full_name": "Asha Mehta", "email": "Asha@Example.com", "preferred_language": "gu"},
    )
    assert response.url == ACCOUNT
    user.refresh_from_db()
    assert (user.full_name, user.email, user.preferred_language) == (
        "Asha Mehta",
        "asha@example.com",
        "gu",
    )
    assert response.cookies[settings.LANGUAGE_COOKIE_NAME].value == "gu"
    # The "saved" message is in the language just chosen, like the page after it.
    with translation.override("gu"):
        saved = translation.gettext("Your details are saved.")
    assert saved != "Your details are saved."
    assert saved in user_client.get(ACCOUNT).content.decode()


def test_an_email_can_only_be_used_once(user_client):
    UserFactory(email="asha@example.com")
    response = user_client.post(
        ACCOUNT,
        {"full_name": "Someone", "email": "ASHA@example.com", "preferred_language": "en"},
    )
    assert response.status_code == 200
    assert "Someone already uses this email address." in response.content.decode()


def test_change_password_keeps_this_device_and_signs_out_others(user_client, user):
    other = Client()
    other.force_login(user)
    response = user_client.post(
        reverse("accounts:change_password"),
        {"current_password": TEST_PASSWORD, "new_password": "mango-season-2027"},
    )
    assert response.url == ACCOUNT
    user.refresh_from_db()
    assert user.check_password("mango-season-2027")
    assert user_client.get(ACCOUNT).status_code == 200
    assert other.get(ACCOUNT).status_code == 302


def test_change_password_needs_the_current_one(user_client, user):
    response = user_client.post(
        reverse("accounts:change_password"),
        {"current_password": "wrong", "new_password": "mango-season-2027"},
    )
    assert "current_password" in response.context["form"].errors
    user.refresh_from_db()
    assert user.check_password(TEST_PASSWORD)


def test_sign_out_on_other_devices(user_client, user):
    other = Client()
    other.force_login(user)
    user_client.post(reverse("accounts:log_out_others"))
    assert user_client.get(ACCOUNT).status_code == 200
    assert other.get(ACCOUNT).status_code == 302


def test_new_recovery_codes_replace_the_old_ones(client):
    user = UserFactory()
    give_two_factor(user)
    old = two_factor.new_recovery_codes(user)
    sign_in_verified(client, user)
    response = client.post(reverse("accounts:recovery_codes"))
    assert response.status_code == 200
    new = response.context["codes"]
    assert len(new) == 10
    assert set(new).isdisjoint(old)
    assert two_factor.recovery_codes_left(user) == 10


def test_turn_off_two_step_sign_in_needs_the_password(client):
    user = UserFactory()
    give_two_factor(user)
    sign_in_verified(client, user)
    url = reverse("accounts:two_factor_off")
    response = client.post(url, {"password": "wrong"})
    assert response.status_code == 200
    assert User.objects.get(pk=user.pk).two_factor_enabled

    response = client.post(url, {"password": TEST_PASSWORD})
    assert response.url == ACCOUNT
    assert not User.objects.get(pk=user.pk).two_factor_enabled
    assert client.get(ACCOUNT).status_code == 200  # still signed in here


def test_operator_staff_cannot_turn_off_two_step_sign_in(client):
    staff = UserFactory(is_staff=True)
    give_two_factor(staff)
    sign_in_verified(client, staff)
    response = client.post(reverse("accounts:two_factor_off"), {"password": TEST_PASSWORD})
    assert response.url == reverse("accounts:two_factor")
    assert User.objects.get(pk=staff.pk).two_factor_enabled
