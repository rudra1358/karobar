"""The Phase 2 journey in a real browser, the way a new business starts:

operator creates a business and an owner invite → the owner joins (in Gujarati)
→ first-login setup → the owner invites a staff member → the staff member joins
(in Hindi) and sees only what their role allows → nobody can open another
business's pages.

Each person gets their own browser context, like three different phones.
"""

import re

import pytest
from django.utils import translation
from playwright.sync_api import expect

from apps.accounts.tests.factories import TEST_PASSWORD
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member

from .conftest import SCREENSHOTS
from .helpers import accessibility_violations, horizontal_overflow, small_tap_targets

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def t(lang: str, text: str) -> str:
    with translation.override(lang):
        return translation.gettext(text)


def check_page(opened_page, name: str) -> None:
    page = opened_page
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SCREENSHOTS / f"journey-{name}.png", full_page=True)
    assert horizontal_overflow(page) == 0, name
    assert small_tap_targets(page) == [], name
    assert accessibility_violations(page) == [], name


def join(page, lang: str, full_name: str) -> None:
    """Fill the invite page as a new person and press Join."""
    page.get_by_label(t("en", "Your full name")).fill(full_name)
    page.locator("#id_password").fill(TEST_PASSWORD)
    page.locator(f"input[name=language][value={lang}]").check()
    page.get_by_role("button", name=t("en", "Join")).click()


def test_operator_to_owner_to_staff(open_page, staff_cookies):
    # 1. The operator creates the business and gets the owner's invite link.
    operator = open_page("/operator/businesses/new/", cookies=staff_cookies)
    page = operator.page
    page.get_by_label("Business name").fill("Patel Hardware")
    page.get_by_label("City or town").fill("Surat")
    page.get_by_label("State").select_option(label="Gujarat")
    page.get_by_label("Language of the business").select_option("gu")
    page.get_by_label("Owner's name").fill("Kiran Patel")
    page.get_by_label("Owner's mobile number").fill("98123 00071")
    page.get_by_role("button", name="Create business and invite link").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Owner invite")
    owner_link = page.locator("#invite-link").input_value()
    assert "/invite/" in owner_link
    assert operator.problems == []

    # 2. The owner opens the link on their phone and joins in Gujarati.
    owner = open_page(owner_link, lang="en")
    page = owner.page
    expect(page.get_by_role("heading", level=1)).to_have_text("Join Patel Hardware")
    check_page(page, "invite-en-phone")
    join(page, "gu", "Kiran Patel")

    # 3. First login goes to setup. Step 1: business details, not GST registered.
    expect(page.locator(".step-count")).to_contain_text("1")
    expect(page.locator("html")).to_have_attribute("lang", "gu")
    check_page(page, "setup-details-gu-phone")
    page.get_by_label(t("gu", "No"), exact=True).check()
    page.get_by_role("button", name=t("gu", "Save and continue")).click()
    # Step 2: language, already Gujarati, and units (all ticked; untick dozen).
    expect(page.locator("input[name=default_language][value=gu]")).to_be_checked()
    check_page(page, "setup-language-gu-phone")
    page.locator("input[name=units]").nth(8).uncheck()
    page.get_by_role("button", name=t("gu", "Save and continue")).click()
    # Step 3: two items with how many are in stock.
    expect(page.locator(".step-count")).to_contain_text("3")
    page.locator("#id_items-0-name").fill("સિમેન્ટ 53 ગ્રેડ")
    page.locator("#id_items-0-unit").select_option(index=8)  # bag (dozen is gone now)
    page.locator("#id_items-0-opening_quantity").fill("40")
    page.locator("#id_items-1-name").fill("PVC pipe 1 inch")
    page.locator("#id_items-1-opening_quantity").fill("25")
    check_page(page, "setup-items-gu-phone")
    page.get_by_role("button", name=t("gu", "Save and continue")).click()
    # Step 4: invite a staff member.
    page.get_by_label(t("gu", "Their name")).fill("Ramesh Solanki")
    page.get_by_label(t("gu", "Their mobile number")).fill("98123 00072")
    page.get_by_label(re.compile("^" + t("gu", "Staff") + ":")).check()
    page.get_by_role("button", name=t("gu", "Make invite link")).click()
    staff_link = page.locator("#invite-link").input_value()
    check_page(page, "setup-share-gu-phone")
    page.get_by_role("link", name=t("gu", "Go to Home")).click()
    expect(page).to_have_url(re.compile(r"/$"))
    assert owner.problems == []

    # 4. The staff member joins in Hindi and sees Home and Stock (no Team, no Settings).
    staff = open_page(staff_link, viewport="desktop")
    page = staff.page
    join(page, "hi", "Ramesh Solanki")
    expect(page).to_have_url(re.compile(r"/$"))
    expect(page.locator("html")).to_have_attribute("lang", "hi")
    expect(page.locator(".app-header__brand")).to_have_text("Patel Hardware")
    joined = t("hi", "You have joined %(business)s.") % {"business": "Patel Hardware"}
    expect(page.locator("#toasts")).to_contain_text(joined)
    nav = page.locator(".top-nav a")
    expect(nav).to_have_text([t("hi", "Home"), t("hi", "Stock")])
    check_page(page, "staff-home-hi-desktop")
    assert staff.problems == []
    # Typing the Team address anyway gets the "not allowed" page.
    response = page.goto("/team/")
    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text(t("hi", "You can't open this page"))
    assert accessibility_violations(page) == []


def test_another_business_is_not_found(open_page, owner_cookies):
    """Signed in to one business, an address from another business is a plain 404,
    and the other business's data never shows."""
    other = make_business(name="Other Traders")
    stranger = make_member(other, SystemRole.STAFF, full_name="Suresh Other")

    opened = open_page(f"/team/{stranger.public_id}/", cookies=owner_cookies)
    page = opened.page
    assert opened.status == 404
    expect(page.get_by_role("heading", level=1)).to_have_text("Page not found")
    expect(page.locator("main")).not_to_contain_text("Suresh Other")
    assert accessibility_violations(page) == []
