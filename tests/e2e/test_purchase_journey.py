"""The Phase 4 journey in a real browser: one order, from an empty supplier list to paid.

owner adds a supplier → a buyer (who can't approve) makes an order on a phone and sends it for
approval → the owner approves it, marks it as sent and makes a WhatsApp link → the supplier
opens the PDF without signing in → a staff member, in Gujarati, receives part of it and sees no
prices → the owner receives the rest, with the bill → pays in two parts → nothing is due, and
the stock ledger agrees.

Names and numbers are made up; the GSTINs come from the test factory.
"""

import re
from decimal import Decimal as D
from urllib.parse import parse_qs, urlsplit

import pytest
from django.conf import settings
from django.test import Client
from django_scopes import scope
from playwright.sync_api import expect

from apps.businesses import roles, services
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_member
from apps.inventory.management.commands.check_stock import find_mismatches
from apps.inventory.models import Item, StockLevel
from apps.inventory.tests.factories import make_item
from apps.purchasing import payments
from apps.purchasing.models import OrderStatus, PurchaseOrder
from apps.purchasing.tests.factories import gst_business, rate, seed_gst_rates
from apps.suppliers.models import Supplier
from apps.suppliers.tests.factories import fake_gstin

from .test_journey import check_page, t

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def _cookies(user, live_server):
    client = Client()
    client.force_login(user)
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    return [{"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}]


def _buyer(business):
    """Someone who makes orders but can't approve them."""
    role = roles.create_role(
        business=business,
        name="Buyer",
        permissions=[
            "items.view",
            "stock.view",
            "prices.purchase.view",
            "suppliers.view",
            "purchasing.po.view",
            "purchasing.po.manage",
        ],
        by=None,
    )
    member = make_member(business, SystemRole.STAFF, full_name="Meena Shah")
    with scope(business=business):
        member.role = role
        member.save()
    return member.user


def _order(business) -> PurchaseOrder:
    with scope(business=business):
        return PurchaseOrder.objects.for_business(business).get()


def test_one_order_from_supplier_to_paid(open_page, live_server):
    seed_gst_rates()
    business = gst_business(name="Shree Ganesh Traders", address="12, Station Road", city="Anand")
    services.set_purchase_rules(business=business, by=None, po_approval_limit=D("10000"))
    owner = make_member(business, SystemRole.OWNER, full_name="Kiran Patel").user
    staff = make_member(business, SystemRole.STAFF, full_name="Ramesh Solanki").user
    make_item(business, "Cement OPC 53", unit_key="bag", local_name="સિમેન્ટ", gst_rate=rate(18))
    make_item(business, "GI pipe 1 inch", unit_key="pcs", gst_rate=rate(18))

    # 1. The owner adds the supplier, GST registered in the same state.
    opened = open_page("/suppliers/new/", cookies=_cookies(owner, live_server))
    page = opened.page
    page.get_by_label("Supplier name").fill("Mehta Steel")
    page.get_by_label("Phone").fill("98123 40011")
    page.get_by_label("GST registered", exact=True).check()
    page.get_by_label("GSTIN", exact=True).fill(fake_gstin("24"))
    page.get_by_role("button", name="Add supplier").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Mehta Steel")

    # 2. The buyer orders 40 bags and 10 pipes: ₹24,780 with GST, over the ₹10,000 limit.
    helper = open_page("/orders/new/", cookies=_cookies(_buyer(business), live_server))
    buyer = helper.page
    buyer.get_by_role("link", name=re.compile("Mehta Steel")).click()
    for name, unit, quantity, price in (
        ("cement", "bag", "40", "365"),
        ("pipe", "pcs", "10", "640"),
    ):
        buyer.get_by_label("Add an item").fill(name)
        buyer.locator("[data-add-item]").first.click()
        box = buyer.get_by_label(f"Quantity ({unit})")
        box.wait_for()
        box.fill(quantity)
        buyer.get_by_label(f"Rate (₹ per {unit})").fill(price)
    expect(buyer.locator("#order-total")).to_contain_text("24,780")
    buyer.get_by_role("button", name="Send for approval").click()
    expect(buyer.get_by_text("is waiting for approval.")).to_be_visible()
    check_page(buyer, "order-waiting-en-phone")
    assert helper.problems == []

    # 3. The owner sees it on Home, approves it, and marks it as sent.
    page.goto("/")
    page.get_by_role("link", name="1 order is waiting for your approval").click()
    page.get_by_role("link", name=re.compile("Mehta Steel")).first.click()
    page.get_by_role("button", name="Approve order").click()
    page.get_by_role("button", name="Mark as sent").click()
    order = _order(business)
    assert (order.status, order.grand_total) == (OrderStatus.SENT, D("24780.00"))
    order_url = page.url

    # 4. A link goes to the supplier, who opens the PDF without signing in.
    page.get_by_role("button", name="Make a link for WhatsApp").click()
    whatsapp = page.get_by_role("link", name="Share on WhatsApp").get_attribute("href")
    message = parse_qs(urlsplit(whatsapp).query)["text"][0]
    assert order.number in message and "₹24,780.00" in message
    supplier_browser = open_page("/sign-in/").page  # no session: a stranger's browser
    answer = supplier_browser.request.get(message.split()[-1])
    assert answer.headers["content-type"] == "application/pdf"

    # 5. Staff, in Gujarati, receive 25 of the 40 bags and none of the pipes.
    helper = open_page("/", lang="gu", cookies=_cookies(staff, live_server))
    worker = helper.page
    worker.locator("main").get_by_role("link", name=t("gu", "Receive goods")).click()
    worker.get_by_role("link", name=order.number).click()
    boxes = worker.locator("input[name$=-quantity]")
    expect(boxes.first).to_have_value("40")
    boxes.first.fill("25")
    boxes.last.fill("0")
    check_page(worker, "receive-gu-phone")
    worker.get_by_role("button", name=t("gu", "Add to stock")).click()
    expect(worker.get_by_role("heading", level=1)).to_contain_text("GRN/")
    assert "₹" not in worker.locator("main").inner_text()  # staff see no prices
    assert helper.problems == []
    assert _order(business).status == OrderStatus.PARTLY_RECEIVED

    # 6. The owner receives the rest, with the bill for it.
    page.goto(order_url)
    page.locator("main").get_by_role("link", name="Receive goods").click()
    expect(page.get_by_label("Came now (bag)")).to_have_value("15")
    page.get_by_label("Bill or challan number").fill("MS/2026/131")
    page.get_by_role("button", name="Add to stock").click()
    expect(page.locator("#toasts")).to_contain_text(f"Everything on {order.number} has come.")
    with scope(business=business):
        stock = {level.item.name: level.quantity for level in StockLevel.objects.all()}
        cement = Item.objects.get(name="Cement OPC 53")
    assert stock == {"Cement OPC 53": D(40), "GI pipe 1 inch": D(10)}
    assert cement.average_cost == D("365.00")

    # 7. Paid in two parts, then nothing is due. Two deliveries mean two bills, each rounded
    # to the rupee: 10,767.50 -> 10,768 and 14,012.50 -> 14,013, a rupee more than the order.
    for amount, mode, status in (("20,000", "UPI", "Partly paid"), ("4,781", "Cash", "Paid")):
        page.goto(order_url)
        page.get_by_role("link", name="Record a payment").click()
        page.get_by_label("Amount paid").fill(amount)
        page.get_by_label(mode, exact=True).check()
        page.get_by_role("button", name="Save payment").click()
        page.get_by_text("The payment is recorded.").wait_for()
        page.goto(order_url)
        expect(page.get_by_text(status, exact=True)).to_be_visible()
    check_page(page, "order-paid-en-phone")
    with scope(business=business):
        supplier = Supplier.objects.get()
    assert payments.supplier_money(supplier).due == 0
    page.goto("/payments/")
    expect(page.get_by_text("Nothing is due.")).to_be_visible()

    assert find_mismatches(business) == []
    assert opened.problems == []
