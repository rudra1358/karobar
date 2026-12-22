"""The Phase 3 journey in a real browser: a business starts keeping stock.

owner adds an item with opening stock → stock comes in → a staff member (in Hindi, on a
desktop) records stock going out and sees no prices → the owner corrects the count →
adds a godown and moves stock there → imports a file with one bad row.

Names and numbers are made up.
"""

import re

import pytest
from django.conf import settings
from django.test import Client
from django_scopes import scope
from playwright.sync_api import expect

from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.inventory.models import Item, StockLevel

from .test_journey import check_page, t

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _cookies(user, live_server):
    client = Client()
    client.force_login(user)
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    return [{"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}]


def _quantities(business, name) -> dict[str, str]:
    with scope(business=business):
        levels = StockLevel.objects.filter(item__name=name).select_related("location")
        return {level.location.name: f"{level.quantity.normalize():f}" for level in levels}


def test_a_business_starts_keeping_stock(open_page, live_server, tmp_path):
    business = make_business(name="Shree Ganesh Traders")
    owner = make_member(business, SystemRole.OWNER, full_name="Kiran Patel").user
    staff = make_member(business, SystemRole.STAFF, full_name="Ramesh Solanki").user

    # 1. The owner adds an item with 10 bags already on the shelf.
    opened = open_page("/stock/items/new/", cookies=_cookies(owner, live_server))
    page = opened.page
    page.get_by_label("Item name").fill("Cement OPC 53 grade")
    page.get_by_label("Unit").select_option(label="Bag (bag)")
    page.get_by_label("Usual purchase price (₹)").fill("372")
    page.locator("input[name=opening_quantity]").fill("10")
    page.get_by_role("button", name="Add item").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Cement OPC 53 grade")
    item_url = page.url

    # 2. 40 more bags come in at ₹380.
    page.get_by_role("link", name="Stock in").click()
    page.locator("input[name=quantity]").fill("40")
    page.locator("input[name=unit_cost]").fill("380")
    check_page(page, "stock-in-en-phone")
    page.get_by_role("button", name="Record stock in").click()
    expect(page.locator("#toasts")).to_contain_text("In stock now: 50")
    assert _quantities(business, "Cement OPC 53 grade") == {"Main": "50"}
    with scope(business=business):
        assert f"{Item.objects.get(name='Cement OPC 53 grade').average_cost}" == "378.40"
    assert opened.problems == []

    # 3. Staff, in Hindi on a desktop, find it from Home and record 12 bags used.
    helper = open_page("/", lang="hi", viewport="desktop", cookies=_cookies(staff, live_server))
    page = helper.page
    page.get_by_role("link", name=t("hi", "Stock out")).first.click()
    page.get_by_label(t("hi", "Which item?")).fill("cement")
    page.get_by_role("button", name=t("hi", "Search")).click()
    page.get_by_role("link", name=re.compile("Cement OPC 53 grade")).first.click()
    page.locator("input[name=quantity]").fill("12")
    page.locator("input[name=reason][value=stock_out_used]").check()
    check_page(page, "stock-out-hi-desktop")
    page.get_by_role("button", name=t("hi", "Record stock out")).click()
    expect(page.locator("#toasts")).to_contain_text("38")
    assert "₹" not in page.locator("main").inner_text()  # staff see no prices
    assert helper.problems == []

    # 4. The owner counts 37 bags: one is missing. The count is corrected.
    page = opened.page
    page.goto(item_url)
    page.get_by_role("link", name="Correct count").click()
    page.locator("input[name=counted]").fill("37")
    page.get_by_role("button", name="Save count").click()
    expect(page.locator("#toasts")).to_contain_text("In stock now: 37")

    # 5. A godown is added in Settings, and 15 bags move there.
    page.goto("/settings/locations/new/")
    page.get_by_label("Location name").fill("Godown")
    page.get_by_role("button", name="Add location").click()
    page.goto(item_url)
    page.get_by_role("link", name="Move stock").click()
    page.locator("select[name=to_location]").select_option(label="Godown")
    page.locator("input[name=quantity]").fill("15")
    check_page(page, "stock-move-en-phone")
    page.get_by_role("button", name="Move stock").click()
    expect(page.locator("#toasts")).to_contain_text("In stock now: 37")
    assert _quantities(business, "Cement OPC 53 grade") == {"Main": "22", "Godown": "15"}

    # 6. A file with three items, one with a unit the business doesn't have.
    upload = tmp_path / "items.csv"
    upload.write_text(
        "Item name,Unit,In stock now\n"
        "Wall putty 20 kg,bag,8\n"
        "Teflon tape,roll,100\n"
        "PVC pipe 1 inch,lengths,25\n",
        encoding="utf-8",
    )
    page.goto("/stock/import/")
    page.locator("input[name=file]").set_input_files(upload)
    page.get_by_role("button", name="Upload and check").click()
    expect(page.get_by_text("1 row has a problem and will be skipped.")).to_be_visible()
    expect(page.get_by_text("“lengths” isn't one of your units")).to_be_visible()
    check_page(page, "import-preview-en-phone")
    page.get_by_role("button", name="Add 2 items").click()
    expect(page.get_by_text("Added 2 items.")).to_be_visible()
    with page.expect_download() as download:
        page.get_by_role("link", name="Download these rows to fix them").click()
    assert download.value.suggested_filename == "rows-to-fix.xlsx"
    assert _quantities(business, "Teflon tape") == {"Main": "100"}
    assert opened.problems == []
