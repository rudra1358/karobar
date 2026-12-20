"""Browser tests: a real Chromium (Playwright) against Django's live test server.

`live_server` (pytest-django) runs the app in a background thread on a free port,
with the test database. `browser` (pytest-playwright) is one headless Chromium for
the whole run; each test opens its own context (like a fresh private window).
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from django.conf import settings
from django.test import Client

from apps.accounts.tests.factories import UserFactory, sign_in_verified

# Playwright's sync API runs an event loop in this thread; Django refuses database
# calls from such a thread unless told it is safe. In tests it is.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

VIEWPORTS = {
    "phone": {"width": 360, "height": 800},
    "desktop": {"width": 1280, "height": 800},
}
LANGUAGES = [code for code, _ in settings.LANGUAGES]
SCREENSHOTS = Path(settings.BASE_DIR) / "test-results" / "screenshots"


@dataclass
class OpenedPage:
    page: object
    status: int
    problems: list[str] = field(default_factory=list)  # console errors, page errors


@pytest.fixture
def staff_cookies(live_server):
    """A signed-in operator, without typing a password: copy the session cookie."""
    client = sign_in_verified(Client(), UserFactory(is_staff=True))
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    return [{"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}]


@pytest.fixture
def open_page(browser, live_server):
    contexts = []

    def _open(path, *, lang="en", viewport="phone", cookies=()):
        context = browser.new_context(viewport=VIEWPORTS[viewport], base_url=live_server.url)
        contexts.append(context)
        language = {"name": settings.LANGUAGE_COOKIE_NAME, "value": lang, "url": live_server.url}
        context.add_cookies([language, *cookies])
        page = context.new_page()
        problems: list[str] = []
        # A blocked script or style (CSP) shows up as a console error.
        page.on(
            "console",
            lambda m: m.type == "error" and problems.append(f"console: {m.text}"),
        )
        page.on("pageerror", lambda error: problems.append(f"page error: {error}"))
        response = page.goto(path)
        page.wait_for_load_state("networkidle")
        return OpenedPage(page=page, status=response.status, problems=problems)

    yield _open
    for context in contexts:
        context.close()


@pytest.fixture
def owner_cookies(live_server):
    """Signed in as the Owner of a new business, by copying the session cookie."""
    from apps.businesses.permissions import SystemRole
    from apps.businesses.tests.factories import make_business, make_member

    membership = make_member(make_business(name="Shree Ganesh Traders"), SystemRole.OWNER)
    client = Client()
    client.force_login(membership.user)
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    return [{"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}]
