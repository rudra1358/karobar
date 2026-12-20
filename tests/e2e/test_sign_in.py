"""Signing in and out in a real browser, in three languages, on a phone and a desktop."""

import re

import pytest
from django.utils import translation
from playwright.sync_api import expect

from apps.accounts.tests.factories import TEST_PASSWORD, UserFactory
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member

from .conftest import LANGUAGES, SCREENSHOTS, VIEWPORTS
from .helpers import accessibility_violations, horizontal_overflow, small_tap_targets

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def t(lang: str, text: str) -> str:
    with translation.override(lang):
        return translation.gettext(text)


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
def test_sign_in_page(open_page, lang, viewport):
    opened = open_page("/sign-in/", lang=lang, viewport=viewport)
    page = opened.page
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SCREENSHOTS / f"sign-in-{lang}-{viewport}.png", full_page=True)

    assert opened.status == 200
    expect(page.get_by_role("heading", level=1)).to_have_text(t(lang, "Sign in"))
    expect(page.get_by_role("button", name=t(lang, "Show"))).to_be_visible()
    assert horizontal_overflow(page) == 0
    assert small_tap_targets(page) == []
    assert accessibility_violations(page) == []
    assert opened.problems == []


def test_sign_in_show_password_and_sign_out(open_page):
    business = make_business(name="Shah Kirana Stores")
    user = make_member(
        business, SystemRole.MANAGER, phone="+919812300002", full_name="Meena Shah"
    ).user
    page = open_page("/sign-in/?next=/more/").page

    page.get_by_label("Mobile number or email").fill("98123 00002")
    password = page.get_by_label("Password", exact=True)
    password.fill(TEST_PASSWORD)
    page.get_by_role("button", name="Show").click()
    expect(password).to_have_attribute("type", "text")
    expect(page.get_by_role("button", name="Hide")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Sign in").click()

    expect(page).to_have_url(re.compile(r"/more/$"))
    expect(page.locator(".app-header__brand")).to_have_text("Shah Kirana Stores")
    account_menu = page.locator(".header-menu").last
    expect(account_menu).to_contain_text(user.full_name)
    account_menu.locator("summary").click()
    account_menu.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Sign in")


def test_lockout_page_in_hindi(open_page):
    UserFactory(phone="+919812300003")
    page = open_page("/sign-in/", lang="hi").page
    for _ in range(5):
        page.locator("#id_username").fill("+919812300003")
        page.locator("#id_password").fill("wrong-password")
        page.locator("form:has(#id_password) button[type=submit]").click()
    expect(page.get_by_role("heading", level=1)).to_have_text(t("hi", "Signing in is paused"))
    assert accessibility_violations(page) == []


def test_two_step_sign_in_set_up_and_use(open_page, owner_cookies):
    from apps.accounts import two_factor
    from apps.accounts.models import User
    from apps.accounts.tests.factories import current_code

    opened = open_page("/account/two-factor/", lang="gu", cookies=owner_cookies)
    page = opened.page
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SCREENSHOTS / "two-factor-setup-gu-phone.png", full_page=True)
    assert horizontal_overflow(page) == 0
    assert small_tap_targets(page) == []
    assert accessibility_violations(page) == []

    owner = User.objects.get(two_factor_enabled=False, memberships__isnull=False)
    page.locator("#id_code").fill(current_code(two_factor.pending_device(owner)))
    page.locator("form:has(#id_code) button[type=submit]").click()
    expect(page.locator(".recovery-codes li")).to_have_count(10)
    page.screenshot(path=SCREENSHOTS / "recovery-codes-gu-phone.png", full_page=True)
    assert accessibility_violations(page) == []
    assert opened.problems == []
