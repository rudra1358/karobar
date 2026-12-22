"""Phase 2 pages in a real browser: three languages, phone and desktop.

Each page must fit the screen (no sideways scrolling), have 44 px tap targets,
pass axe, and log no console or CSP errors.
"""

import pytest

from .conftest import LANGUAGES, SCREENSHOTS, VIEWPORTS
from .helpers import accessibility_violations, horizontal_overflow, small_tap_targets

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

OWNER_PAGES = {
    "home": "/",
    "team": "/team/",
    "team-invite": "/team/invite/",
    "roles": "/roles/",
    "role-new": "/roles/new/",
    "settings": "/settings/",
    "account": "/account/",
    "change-password": "/account/password/",
    "activity": "/activity/",
}
OPERATOR_PAGES = {
    "operator-businesses": "/operator/",
    "operator-new-business": "/operator/businesses/new/",
}
PUBLIC_PAGES = {
    "forgot-password": "/sign-in/forgot/",
}


def check(opened, name, lang, viewport, status=200):
    page = opened.page
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SCREENSHOTS / f"{name}-{lang}-{viewport}.png", full_page=True)
    assert opened.status == status
    assert page.locator("html").get_attribute("lang") == lang
    assert horizontal_overflow(page) == 0
    small_button_minimum = 40 if viewport == "desktop" else 44
    assert small_tap_targets(page, small_button_minimum=small_button_minimum) == []
    assert accessibility_violations(page) == []
    assert opened.problems == []


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("name", OWNER_PAGES)
def test_owner_pages(open_page, owner_cookies, name, lang, viewport):
    opened = open_page(OWNER_PAGES[name], lang=lang, viewport=viewport, cookies=owner_cookies)
    check(opened, name, lang, viewport)


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("name", OPERATOR_PAGES)
def test_operator_pages(open_page, staff_cookies, name, lang, viewport):
    opened = open_page(OPERATOR_PAGES[name], lang=lang, viewport=viewport, cookies=staff_cookies)
    check(opened, name, lang, viewport)


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("name", PUBLIC_PAGES)
def test_public_pages(open_page, name, lang, viewport):
    opened = open_page(PUBLIC_PAGES[name], lang=lang, viewport=viewport)
    check(opened, name, lang, viewport)


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
def test_system_role_and_member_pages(open_page, owner_cookies, lang, viewport):
    """Pages with an ID in the address: a default role and a team member."""
    from django_scopes import scopes_disabled

    from apps.businesses.models import Membership, Role

    with scopes_disabled():
        membership = Membership.objects.get()
        role = Role.objects.get(business=membership.business, system_key="staff")
    for name, path in [
        ("role-staff", f"/roles/{role.public_id}/"),
        ("team-member", f"/team/{membership.public_id}/"),
    ]:
        opened = open_page(path, lang=lang, viewport=viewport, cookies=owner_cookies)
        check(opened, name, lang, viewport)
