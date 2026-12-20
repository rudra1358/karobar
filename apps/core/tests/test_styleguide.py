import json

import pytest
from django.conf import settings
from django.urls import reverse

from apps.accounts.tests.factories import UserFactory, sign_in_verified

pytestmark = pytest.mark.django_db

STYLEGUIDE = "/styleguide/"


@pytest.fixture
def staff_client(client):
    return sign_in_verified(client, UserFactory(is_staff=True))


def test_anonymous_visitor_is_sent_to_login(client):
    response = client.get(STYLEGUIDE)
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))


def test_logged_in_non_staff_cannot_open_it(client):
    client.force_login(UserFactory(is_staff=False))
    response = client.get(STYLEGUIDE)
    assert response.status_code == 404  # owners and staff don't learn the page exists


@pytest.mark.parametrize("language", ["en", "gu", "hi"])
def test_staff_see_it_in_every_language(staff_client, language):
    staff_client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
    response = staff_client.get(STYLEGUIDE)
    assert response.status_code == 200
    html = response.content.decode()
    assert f'<html lang="{language}"' in html
    assert "₹1,25,000.00" in html  # Indian grouping in the numbers section


def test_form_errors_are_shown_and_linked(staff_client):
    html = staff_client.get(STYLEGUIDE).content.decode()
    assert "There is a problem" in html
    assert 'href="#err_quantity"' in html  # the summary links to the field
    assert 'aria-invalid="true"' in html
    assert 'aria-describedby="err_quantity-hint err_quantity-error"' in html
    assert 'value="twelve"' in html  # what the person typed is kept


def test_htmx_partial_returns_only_the_table(staff_client):
    response = staff_client.get(STYLEGUIDE, {"partial": "stock-table"}, HTTP_HX_REQUEST="true")
    html = response.content.decode()
    assert response.status_code == 200
    assert html.lstrip().startswith('<div class="table-wrap" id="stock-table"')
    assert "<html" not in html


def test_toast_endpoint_sends_an_ascii_hx_trigger_header(staff_client):
    staff_client.cookies[settings.LANGUAGE_COOKIE_NAME] = "gu"
    response = staff_client.post(reverse("core:styleguide_toast"))
    assert response.status_code == 204
    header = response["HX-Trigger"]
    assert header.isascii()  # HTTP headers can't carry Gujarati letters directly
    payload = json.loads(header)["showToast"]
    assert payload["kind"] == "ok"
    assert payload["message"]


def test_toast_endpoint_refuses_get(staff_client):
    assert staff_client.get(reverse("core:styleguide_toast")).status_code == 405


def test_toast_endpoint_needs_csrf_token(client):
    client.handler.enforce_csrf_checks = True
    client.force_login(UserFactory(is_staff=True))
    assert client.post(reverse("core:styleguide_toast")).status_code == 403
