"""Phase 4 pages in a real browser: three languages, phone and desktop.

The same checks as the earlier pages (test_business_pages.check): fits the screen,
44 px tap targets, axe, no console or CSP errors. Names, phone numbers and GSTINs are
made up (fake_gstin: a fictional PAN with a correct check character).
"""

from decimal import Decimal as D

import pytest
from django.conf import settings
from django.test import Client
from playwright.sync_api import expect

from .conftest import LANGUAGES, VIEWPORTS
from .test_business_pages import check

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.fixture
def buyer(live_server):
    """An Owner's session cookie and the public IDs the pages need."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.businesses.permissions import SystemRole
    from apps.businesses.tests.factories import make_business, make_member
    from apps.inventory import importing
    from apps.suppliers.tests.factories import fake_gstin, make_supplier

    membership = make_member(make_business(name="Shree Ganesh Traders"), SystemRole.OWNER)
    business, owner = membership.business, membership.user
    business.state = "24"
    business.gst_registered = True
    business.gstin = fake_gstin("24", "ZZBPZ0002Z")
    business.save()
    mehta = make_supplier(
        business,
        name="Mehta Steel and Pipes",
        contact_person="Kiran Mehta",
        phone="+919812340011",
        registration="registered",
        gstin=fake_gstin("24"),
        state="27",  # differs from the GSTIN: the page warns
        city="Ahmedabad",
        payment_days=30,
        opening_balance=D("18500"),
    )
    make_supplier(business, name="શ્રી ગણેશ ટ્રેડર્સ", city="Rajkot", phone="+919812340022")
    make_supplier(business, name="श्री गणेश ट्रेडर्स", city="Indore")
    upload = SimpleUploadedFile(
        "suppliers.csv",
        (
            b"Supplier name,Phone,GSTIN,State\n"
            b"Asha Paints,98123 40033,,Gujarat\n"
            b"Mehta Steel and Pipes,,,\n"
            b"Ravi Transport,12,,Gujrat\n"
        ),
    )
    job = importing.create_job(business=business, by=owner, kind="suppliers", upload=upload)
    orders = _orders(business, mehta)
    client = Client()
    client.force_login(owner)
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    return {
        "cookies": [
            {"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}
        ],
        "supplier": mehta.public_id,
        "job": job.public_id,
        **orders,
    }


def _orders(business, supplier):
    """A draft of two lines and a sent order with a revision, for the order pages."""
    from apps.gst.models import GstRate
    from apps.inventory.tests.factories import make_item
    from apps.purchasing import orders
    from apps.purchasing.tests.factories import line, make_order, seed_gst_rates

    seed_gst_rates()
    eighteen = GstRate.objects.get(rate=18)
    cement = make_item(
        business, "Cement OPC 53", unit_key="bag", local_name="સિમેન્ટ", gst_rate=eighteen
    )
    pipe = make_item(
        business, "GI pipe 1 inch", unit_key="pcs", local_name="जीआई पाइप", gst_rate=eighteen
    )
    draft = make_order(
        business, supplier, [line(cement, "50", "372"), line(pipe, "12", "640", "5")]
    )
    sent = make_order(business, supplier, [line(cement, "100", "370")])
    orders.mark_sent(order=sent, by=None, can_approve=True)
    from django_scopes import scope

    with scope(business=business):
        with_lines = list(sent.lines.all())
    orders.change_order(
        order=sent,
        by=None,
        lines=[orders.LineInput(item=cement, quantity=D("120"), rate=D("368"), line=with_lines[0])],
        can_approve=True,
        reason="Supplier's new rate",
    )
    from apps.purchasing import sharing

    shared = make_order(business, supplier, [line(cement, "10", "368")])
    shared = orders.mark_sent(order=shared, by=None, can_approve=True)
    sharing.make_link(order=shared, by=None)
    return {
        "draft": draft.public_id,
        "sent": sent.public_id,
        "shared": shared.public_id,
        "item": cement.public_id,
    }


PAGES = {
    "suppliers": "/suppliers/",
    "suppliers-search-none": "/suppliers/?q=tile",
    "supplier-new": "/suppliers/new/",
    "supplier": "/suppliers/{supplier}/",
    "supplier-edit": "/suppliers/{supplier}/edit/",
    "supplier-import": "/suppliers/import/",
    "supplier-import-preview": "/suppliers/import/{job}/",
    "purchase-settings": "/settings/#purchase-h",
    "orders": "/orders/?show=all",
    "order-pick-supplier": "/orders/new/",
    "order-new": "/orders/new/?supplier={supplier}&item={item}",
    "order-draft": "/orders/{draft}/",
    "order-edit": "/orders/{draft}/edit/",
    "order-sent": "/orders/{sent}/",
    "order-shared": "/orders/{shared}/",
    "order-revise": "/orders/{sent}/edit/",
    "order-cancel": "/orders/{sent}/cancel/",
}


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("name", PAGES)
def test_purchase_pages(open_page, buyer, name, lang, viewport):
    path = PAGES[name].format(**buyer)
    opened = open_page(path, lang=lang, viewport=viewport, cookies=buyer["cookies"])
    check(opened, name, lang, viewport)


def test_an_empty_suppliers_list_says_what_to_do(open_page, owner_cookies):
    opened = open_page("/suppliers/", cookies=owner_cookies)
    check(opened, "suppliers-empty", "en", "phone")
    assert opened.page.get_by_role("heading", name="No suppliers yet").is_visible()


def test_the_gstin_box_shows_only_for_registered_suppliers(open_page, owner_cookies):
    opened = open_page("/suppliers/new/", cookies=owner_cookies)
    page = opened.page
    gstin = page.get_by_label("GSTIN", exact=True)
    assert not gstin.is_visible()
    page.get_by_label("GST registered", exact=True).check()
    assert gstin.is_visible()
    page.get_by_label("Composition scheme (charges no GST)").check()
    assert gstin.is_visible()
    page.get_by_label("Not GST registered").check()
    assert not gstin.is_visible()


def test_the_order_form_adds_lines_and_keeps_the_total_live(open_page, buyer):
    """Phone first: find an item, type the quantity, see the total; Enter goes to the
    next line; Remove takes a line away; Save draft keeps it."""
    path = f"/orders/new/?supplier={buyer['supplier']}"
    opened = open_page(path, viewport="phone", cookies=buyer["cookies"])
    page = opened.page
    total = page.locator("#order-total")
    assert total.inner_text() == "₹0.00"

    search = page.get_by_label("Add an item")
    search.fill("ceme")
    page.locator("[data-add-item]").first.click()
    quantity = page.get_by_label("Quantity (bag)")
    quantity.wait_for()
    expect(quantity).to_be_focused()
    quantity.fill("10")
    expect(total).to_contain_text("4,342")
    # 10 x ₹368 (the last rate, from the revised order) = 3,680 + 18% GST = 4,342.40 → 4,342
    quantity.press("Enter")
    expect(page.locator("#item-q")).to_be_focused()

    page.get_by_label("Add an item").fill("pipe")
    page.get_by_label("Add an item").press("Enter")
    page.get_by_label("Quantity (pcs)").wait_for()
    page.get_by_label("Quantity (pcs)").fill("2")
    page.get_by_label("Rate (₹ per pcs)").fill("640")
    expect(total).to_contain_text("5,853")

    page.locator("[data-order-line]").first.get_by_role("button", name="Remove").click()
    expect(total).to_contain_text("1,510")
    check(opened, "order-form-live", "en", "phone")

    page.get_by_role("button", name="Save draft").click()
    page.get_by_text("The draft order is saved.").wait_for()
    assert page.get_by_role("heading", name="Draft order").is_visible()


# Stands in for a phone's share menu: headless Chromium has none. It notes what it was
# given; the first time it refuses, as Android does when the PDF took too long.
FAKE_SHARE = """
window.shared = [];
window.refuse = REFUSE;
navigator.canShare = (data) => data.files.every((file) => file.type === "application/pdf");
navigator.share = async (data) => {
  if (window.refuse) { window.refuse = false; throw new DOMException("", "NotAllowedError"); }
  const start = await data.files[0].slice(0, 4).text();
  window.shared.push(`${data.title} | ${data.files[0].name} | ${start}`);
};
"""


@pytest.mark.parametrize("refuse", ["false", "true"])
def test_share_pdf_hands_the_file_to_the_phones_share_menu(open_page, buyer, refuse):
    opened = open_page(f"/orders/{buyer['sent']}/", viewport="phone", cookies=buyer["cookies"])
    page = opened.page
    button = page.get_by_role("button", name="Share PDF")
    expect(button).to_be_hidden()  # this browser can't share files

    page.add_init_script(FAKE_SHARE.replace("REFUSE", refuse))
    page.reload()
    button.click()
    if refuse == "true":
        expect(page.get_by_text("The PDF is ready. Tap Share PDF again.")).to_be_visible()
        button.click()
    expect(button).to_be_enabled()
    expect(page.locator(".share [role=status]")).to_be_empty()
    number = page.locator("h1").inner_text().strip()
    assert page.evaluate("() => window.shared") == [
        f"{number} | {number.replace('/', '-')}.pdf | %PDF"
    ]
    check(opened, f"order-share-file-{refuse}", "en", "phone")


def test_a_link_is_made_shown_and_turned_off(open_page, buyer):
    opened = open_page(f"/orders/{buyer['sent']}/", viewport="phone", cookies=buyer["cookies"])
    page = opened.page
    page.get_by_role("button", name="Make a link for WhatsApp").click()
    box = page.get_by_label("Link to the PDF")
    box.wait_for()
    url = box.input_value()
    whatsapp = page.get_by_role("link", name="Share on WhatsApp").get_attribute("href")
    assert whatsapp.startswith("https://wa.me/919812340011?text=")
    assert page.request.get(url).headers["content-type"] == "application/pdf"

    page.get_by_role("button", name="Turn off link").click()
    page.get_by_text("The link is turned off.").wait_for()
    assert page.request.get(url).status == 404


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_dead_link_page(open_page, lang, viewport):
    opened = open_page("/p/not-a-real-token/", lang=lang, viewport=viewport)
    assert opened.status == 404
    # The browser itself notes the 404 in its console; anything else is a problem.
    opened.problems[:] = [p for p in opened.problems if "404" not in p]
    check(opened, "order-link-dead", lang, viewport, status=404)
