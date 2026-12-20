"""The Phase 1 exit check in a real browser: the styleguide and error pages in
English, Gujarati and Hindi, on a 360 px phone and a 1280 px desktop."""

import pytest
from django.utils import translation
from playwright.sync_api import expect

from .conftest import LANGUAGES, SCREENSHOTS, VIEWPORTS
from .helpers import accessibility_violations, horizontal_overflow, small_tap_targets

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
def test_styleguide(open_page, staff_cookies, lang, viewport):
    opened = open_page("/styleguide/", lang=lang, viewport=viewport, cookies=staff_cookies)
    page = opened.page
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SCREENSHOTS / f"styleguide-{lang}-{viewport}.png", full_page=True)

    assert opened.status == 200
    assert page.locator("html").get_attribute("lang") == lang
    assert horizontal_overflow(page) == 0
    small_button_minimum = 40 if viewport == "desktop" else 44
    assert small_tap_targets(page, small_button_minimum=small_button_minimum) == []
    assert accessibility_violations(page) == []
    assert opened.problems == []


@pytest.mark.parametrize("viewport", VIEWPORTS)
def test_language_switcher_keeps_you_on_the_same_page(open_page, staff_cookies, viewport):
    page = open_page("/styleguide/", viewport=viewport, cookies=staff_cookies).page
    language_menu = page.locator(".header-menu").first
    language_menu.locator("summary").click()
    language_menu.get_by_role("button", name="ગુજરાતી").click()
    expect(page.locator("html")).to_have_attribute("lang", "gu")
    assert page.url.endswith("/styleguide/")


def test_compact_rows_toggle_is_remembered(open_page, staff_cookies):
    page = open_page("/styleguide/", viewport="desktop", cookies=staff_cookies).page
    toggle = page.locator("[data-density-toggle]")
    first_row = page.locator("#stock-table tbody tr").first
    comfortable = first_row.bounding_box()["height"]

    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed", "true")
    assert first_row.bounding_box()["height"] < comfortable

    page.reload()
    expect(page.locator("[data-density-toggle]")).to_have_attribute("aria-pressed", "true")


def test_htmx_partial_refresh_and_toast(open_page, staff_cookies):
    opened = open_page("/styleguide/", viewport="desktop", cookies=staff_cookies)
    page = opened.page

    with page.expect_response(lambda r: "partial=stock-table" in r.url) as refresh:
        page.locator("[hx-get*='partial=stock-table']").click()
    assert refresh.value.status == 200
    expect(page.locator("#stock-table tbody tr").first).to_be_visible()

    page.locator("[hx-post]").first.click()
    expect(page.locator("#toasts .toast").last).to_contain_text("Order saved as draft.")
    assert opened.problems == []


def test_confirmation_dialog_works_with_the_keyboard(open_page, staff_cookies):
    page = open_page("/styleguide/", viewport="desktop", cookies=staff_cookies).page
    opener = page.locator("[data-open-dialog='sg-cancel-order']")
    dialog = page.locator("#sg-cancel-order")

    opener.focus()
    page.keyboard.press("Enter")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button", name="Keep order")).to_be_focused()

    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    expect(opener).to_be_focused()


@pytest.mark.parametrize("lang", LANGUAGES)
def test_404_page(open_page, lang):
    opened = open_page("/no-such-page/", lang=lang)
    page = opened.page
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SCREENSHOTS / f"404-{lang}-phone.png", full_page=True)

    with translation.override(lang):
        heading = translation.gettext("Page not found")
    assert opened.status == 404
    expect(page.get_by_role("heading", level=1)).to_have_text(heading)
    assert horizontal_overflow(page) == 0
    assert small_tap_targets(page) == []
    assert accessibility_violations(page) == []
    # The 404 status itself is reported as a failed resource; nothing else may be.
    assert [p for p in opened.problems if "404 (Not Found)" not in p] == []
