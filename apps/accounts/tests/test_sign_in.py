"""Signing in and out: the backend, the page, lockouts, rate limits, sessions, language."""

import logging
from importlib import import_module

import pytest
from django.conf import settings
from django.contrib.auth import authenticate
from django.test import Client, RequestFactory
from django.urls import reverse

from apps.accounts import services
from apps.accounts.identifiers import normalise_login
from apps.accounts.tests.factories import TEST_PASSWORD, UserFactory

pytestmark = pytest.mark.django_db

SIGN_IN = "/sign-in/"
PHONE = "+919812300001"


@pytest.fixture
def asha():
    return UserFactory(phone=PHONE, email="Asha@Example.com", preferred_language="gu")


def sign_in(client, username, password=TEST_PASSWORD, **extra):
    return client.post(SIGN_IN, {"username": username, "password": password, **extra})


# --- What people type -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("98123 00001", PHONE),
        ("+91 98123-00001", PHONE),
        ("098123 00001", PHONE),
        (" Asha@Example.COM ", "asha@example.com"),
        ("", ""),
        (None, ""),
        ("12345", "12345"),  # not a valid number: kept, matches nobody
    ],
)
def test_normalise_login(typed, expected):
    assert normalise_login(typed) == expected


# --- The backend ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "typed", ["98123 00001", "+919812300001", "asha@example.com", "ASHA@example.com"]
)
def test_sign_in_with_phone_in_any_format_or_email_in_any_case(asha, typed):
    request = RequestFactory().post(SIGN_IN)
    assert authenticate(request, username=typed, password=TEST_PASSWORD) == asha


def test_wrong_password_unknown_number_and_inactive_user_are_refused(asha):
    request = RequestFactory().post(SIGN_IN)
    assert authenticate(request, username=PHONE, password="wrong") is None
    assert authenticate(request, username="+919800099999", password=TEST_PASSWORD) is None
    asha.is_active = False
    asha.save()
    assert authenticate(request, username=PHONE, password=TEST_PASSWORD) is None


# --- The page -----------------------------------------------------------------------------


def test_sign_in_page_shows_the_form_and_no_menus(client):
    response = client.get(SIGN_IN)
    assert response.status_code == 200
    html = response.content.decode()
    assert 'autocomplete="current-password"' in html
    assert "data-password-toggle" in html
    assert 'name="remember"' in html
    assert 'class="bottom-bar"' not in html  # no navigation before sign-in


def test_pages_need_sign_in(client):
    response = client.get(reverse("core:home"))
    assert response.status_code == 302
    assert response["Location"] == f"{SIGN_IN}?next=/"


def test_signing_in_goes_to_next_and_ends_with_the_browser_by_default(client, asha):
    response = sign_in(client, "98123 00001", next="/more/")
    assert response.status_code == 302
    assert response["Location"] == "/more/"
    assert client.session.get_expire_at_browser_close()


def test_remember_this_device_keeps_the_session_for_30_days(client, asha):
    sign_in(client, PHONE, remember="on")
    assert not client.session.get_expire_at_browser_close()
    assert client.session.get_expiry_age() == 30 * 24 * 60 * 60


def test_sign_in_applies_the_saved_language(client, asha):
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"
    response = sign_in(client, PHONE)
    assert response.cookies[settings.LANGUAGE_COOKIE_NAME].value == "gu"


def test_unsafe_next_is_ignored(client, asha):
    response = sign_in(client, PHONE, next="https://evil.example/")
    assert response["Location"] == "/"


def test_wrong_password_shows_a_plain_message(client, asha):
    response = sign_in(client, PHONE, password="wrong")
    assert response.status_code == 200
    assert "is not right" in response.content.decode()
    assert "_auth_user_id" not in client.session


def test_signed_in_visitor_is_sent_on_from_the_sign_in_page(user_client):
    assert user_client.get(SIGN_IN).status_code == 302


def test_sign_in_rotates_the_session_key(client, asha):
    session = client.session  # a session that exists before sign-in
    session["planted"] = "x"
    session.save()
    before = session.session_key
    sign_in(client, PHONE)
    assert client.session.session_key != before


def test_failed_sign_in_logs_no_number_or_ip(client, asha, caplog):
    caplog.set_level(logging.DEBUG)
    for _ in range(6):
        sign_in(client, PHONE, password="wrong")
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert "98123" not in text
    assert "127.0.0.1" not in text


# --- Lockout (django-axes) and the rate limit ------------------------------------------------


def test_five_wrong_passwords_lock_the_number_for_15_minutes(client, asha):
    for _ in range(4):
        assert sign_in(client, PHONE, password="wrong").status_code == 200
    # The fifth failure locks; a different way of writing the number counts the same.
    response = sign_in(client, "98123 00001", password="wrong")
    assert response.status_code == 429
    assert "15 minutes" in response.content.decode()
    # Even the right password is refused while locked.
    assert sign_in(client, PHONE).status_code == 429
    assert "_auth_user_id" not in client.session


def test_lockout_is_per_number(client, asha):
    other = UserFactory()
    for _ in range(5):
        sign_in(client, PHONE, password="wrong")
    assert sign_in(client, str(other.phone)).status_code == 302


def test_a_right_password_resets_the_count(client, asha):
    for _ in range(4):
        sign_in(client, PHONE, password="wrong")
    assert sign_in(client, PHONE).status_code == 302
    client.post(reverse("accounts:logout"))
    for _ in range(4):
        assert sign_in(client, PHONE, password="wrong").status_code == 200


def test_many_tries_from_one_ip_are_rate_limited(client):
    for n in range(30):
        assert sign_in(client, f"+9198000{n:05d}", password="wrong").status_code == 200
    response = sign_in(client, "+919800099999", password="wrong")
    assert response.status_code == 429
    assert "Too many tries" in response.content.decode()
    assert client.get(SIGN_IN).status_code == 200  # reading the page is never limited


# --- Signing out and sessions -----------------------------------------------------------------


def test_sign_out_needs_post(owner_client):
    assert owner_client.get(reverse("accounts:logout")).status_code == 405
    response = owner_client.post(reverse("accounts:logout"))
    assert response["Location"] == SIGN_IN
    assert owner_client.get(reverse("core:home")).status_code == 302


def test_header_has_a_sign_out_button(owner_client, owner):
    html = owner_client.get(reverse("core:home")).content.decode()
    assert f'action="{reverse("accounts:logout")}"' in html
    assert owner.full_name in html


def test_log_out_other_devices_keeps_this_one(owner):
    this_device, other_device = Client(), Client()
    this_device.force_login(owner)
    other_device.force_login(owner)

    store = import_module(settings.SESSION_ENGINE).SessionStore
    session = store(this_device.session.session_key)
    request = RequestFactory().get("/")
    request.session, request.user = session, owner
    services.log_out_other_devices(owner, request)
    session.save()
    # In a real view the response carries the new session cookie; copy it by hand here.
    this_device.cookies[settings.SESSION_COOKIE_NAME] = session.session_key

    assert this_device.get(reverse("core:home")).status_code == 200
    assert other_device.get(reverse("core:home")).status_code == 302


def test_changing_the_password_signs_out_other_sessions(owner):
    device = Client()
    device.force_login(owner)
    owner.set_password("a-new-password-99")
    owner.save()
    assert device.get(reverse("core:home")).status_code == 302


# --- Language ---------------------------------------------------------------------------------


def test_switching_language_is_saved_on_the_account(user_client, user):
    user_client.post(reverse("set_language"), {"language": "hi", "next": "/"})
    user.refresh_from_db()
    assert user.preferred_language == "hi"


def test_switching_to_an_unknown_language_changes_nothing(user_client, user):
    user_client.post(reverse("set_language"), {"language": "xx", "next": "/"})
    user.refresh_from_db()
    assert user.preferred_language == "en"


def test_anonymous_language_switch_only_sets_the_cookie(client):
    response = client.post(reverse("set_language"), {"language": "gu", "next": SIGN_IN})
    assert response.cookies[settings.LANGUAGE_COOKIE_NAME].value == "gu"
