"""Error pages, request reference codes, the Content-Security-Policy header and logging."""

import html
import logging
import re

import pytest
from django.conf import settings
from django.http import HttpResponse
from django.test import Client, RequestFactory, override_settings
from django.utils import translation

from apps.core.request_id import RequestIDFilter, RequestIDMiddleware, current_request_id

pytestmark = pytest.mark.django_db

REFERENCE = re.compile(r"^[2-9A-HJKMNP-TV-Z]{4}-[2-9A-HJKMNP-TV-Z]{4}$")
ERROR_URLS = "apps.core.tests.error_urls"


def page_text(response) -> str:
    return html.unescape(response.content.decode())


def failing_client() -> Client:
    """A test client that returns the 500 page instead of re-raising the exception."""
    return Client(raise_request_exception=False)


# --- Reference codes -------------------------------------------------------------------


def test_every_response_has_a_reference_code(client):
    first = client.get("/")["X-Request-ID"]
    second = client.get("/")["X-Request-ID"]
    assert REFERENCE.match(first)
    assert first != second


def test_a_reference_code_sent_by_the_browser_is_ignored(client):
    response = client.get("/", headers={"X-Request-ID": "CHOSEN-BY-ME"})
    assert response["X-Request-ID"] != "CHOSEN-BY-ME"


def test_log_records_carry_the_code_of_their_request():
    seen = {}

    def view(request):
        record = logging.LogRecord("test", logging.INFO, __file__, 1, "msg", None, None)
        RequestIDFilter().filter(record)
        seen["in_request"] = record.request_id
        return HttpResponse()

    response = RequestIDMiddleware(view)(RequestFactory().get("/"))
    assert seen["in_request"] == response["X-Request-ID"]


def test_djangos_not_found_line_carries_the_code_and_it_is_cleared_after(client, caplog):
    # Django logs "Not Found" after the response has left all middleware.
    caplog.handler.addFilter(RequestIDFilter())
    response = client.get("/no-such-page/")
    record = next(r for r in caplog.records if r.name == "django.request")
    assert record.request_id == response["X-Request-ID"]
    assert current_request_id() == "-"  # cleared when the request finished


# --- Error pages -----------------------------------------------------------------------


def test_404_page_is_friendly(client):
    response = client.get("/no-such-page/")
    assert response.status_code == 404
    text = page_text(response)
    assert "Page not found" in text
    assert 'href="/"' in text
    assert "Traceback" not in text


@pytest.mark.parametrize("language", ["gu", "hi"])
def test_404_page_is_translated(client, language):
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = language
    response = client.get("/no-such-page/")
    with translation.override(language):
        heading = translation.gettext("Page not found")
    assert heading != "Page not found", "missing draft translation"
    assert f'<html lang="{language}">' in response.content.decode()
    assert heading in page_text(response)


@override_settings(ROOT_URLCONF=ERROR_URLS)
def test_500_page_shows_the_reference_and_hides_the_error():
    response = failing_client().get("/test-errors/500/")
    assert response.status_code == 500
    text = page_text(response)
    assert "Something went wrong on our side" in text
    assert response["X-Request-ID"] in text
    assert "secret detail" not in text
    assert "RuntimeError" not in text


@override_settings(ROOT_URLCONF=ERROR_URLS)
def test_500_is_logged_with_the_traceback(caplog):
    failing_client().get("/test-errors/500/")
    record = next(r for r in caplog.records if r.name == "django.request")
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None


@override_settings(ROOT_URLCONF=ERROR_URLS)
def test_403_page_is_friendly():
    response = failing_client().get("/test-errors/403/")
    assert response.status_code == 403
    text = page_text(response)
    assert "You can't open this page" in text
    assert "internal reason" not in text


@override_settings(ROOT_URLCONF=ERROR_URLS)
def test_400_page_is_friendly():
    response = failing_client().get("/test-errors/400/")
    assert response.status_code == 400
    text = page_text(response)
    assert "We couldn't read that request" in text
    assert response["X-Request-ID"] in text
    assert "internal reason" not in text


def test_csrf_failure_page_says_what_to_do():
    response = Client(enforce_csrf_checks=True).post("/i18n/setlang/", {"language": "gu"})
    assert response.status_code == 403
    text = page_text(response)
    assert "This form has expired" in text
    assert "CSRF" not in text
    assert response["X-Request-ID"] in text


# --- Content Security Policy ---------------------------------------------------------------


def test_pages_send_a_strict_content_security_policy(client):
    policy = client.get("/")["Content-Security-Policy"]
    assert "default-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "object-src 'none'" in policy
    assert "unsafe-inline" not in policy
    assert "unsafe-eval" not in policy


def test_error_pages_also_send_the_policy(client):
    assert "default-src 'self'" in client.get("/no-such-page/")["Content-Security-Policy"]


# --- Logging -----------------------------------------------------------------------------


def test_logs_never_contain_the_query_string(client, caplog):
    # Query strings can hold search terms or phone numbers; Django logs the path only.
    client.get("/no-such-page/?phone=%2B919812345678")
    assert "Not Found: /no-such-page/" in caplog.text
    assert "9812345678" not in caplog.text
