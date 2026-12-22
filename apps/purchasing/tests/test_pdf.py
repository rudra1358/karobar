"""The purchase order PDF (Phase 4 step 5): what it prints, in which language, from
which data, and that it never reaches the network.

Needs WeasyPrint and poppler-utils (pdftotext, pdftoppm), both in the dev image. Each
language's first page is also saved as a PNG under test-results/screenshots/ so a person
can look at the fonts and the layout (the phase's exit asks for that check).
"""

import logging
import shutil
import subprocess
from decimal import Decimal as D
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse
from django_scopes import scope

from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_member
from apps.inventory.tests.factories import make_item
from apps.purchasing import orders, pdf
from apps.purchasing.tests.factories import gst_business, gst_supplier, line, make_order, rate
from apps.suppliers import services as supplier_services
from apps.suppliers.tests.factories import fake_gstin, make_supplier

pytestmark = pytest.mark.django_db

SCREENSHOTS = Path(settings.BASE_DIR) / "test-results" / "screenshots"


def _tool(name: str) -> str:
    """Full path of a poppler-utils program (in the dev image, D-055)."""
    path = shutil.which(name)
    assert path, f"{name} is missing: rebuild the dev image (docker compose build web)"
    return path


def _text(content: bytes) -> str:
    """The PDF's text, laid out roughly as on the page."""
    done = subprocess.run(  # noqa: S603
        [_tool("pdftotext"), "-layout", "-", "-"], input=content, capture_output=True, check=True
    )
    return done.stdout.decode("utf-8")


def _pages(content: bytes) -> int:
    done = subprocess.run(  # noqa: S603
        [_tool("pdfinfo"), "-"], input=content, capture_output=True, check=True
    )
    info = dict(row.split(":", 1) for row in done.stdout.decode().splitlines() if ":" in row)
    return int(info["Pages"])


def _save_png(content: bytes, name: str) -> None:
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)
    subprocess.run(  # noqa: S603
        [_tool("pdftoppm"), "-png", "-r", "110", "-singlefile", "-", str(SCREENSHOTS / name)],
        input=content,
        check=True,
    )


def _render(order, caplog) -> bytes:
    """Render, and fail on any WeasyPrint warning (a missing glyph, a refused file)."""
    with caplog.at_level(logging.WARNING, logger="weasyprint"):
        content = pdf.render(order)
    assert [r.getMessage() for r in caplog.records if r.name.startswith("weasyprint")] == []
    assert content.startswith(b"%PDF")
    return content


@pytest.fixture
def shop():
    return gst_business(
        address="12, Station Road", city="Anand", pin_code="388001", email="orders@example.com"
    )


@pytest.fixture
def owner(shop):
    return make_member(shop, SystemRole.OWNER).user


def _send(order, owner):
    return orders.mark_sent(order=order, by=owner, can_approve=True)


# --- What it prints --------------------------------------------------------------------------


def test_a_sent_order_prints_everything_the_supplier_needs(shop, owner, caplog):
    supplier = gst_supplier(shop, address="Plot 4, GIDC", city="Vapi", pin_code="396195")
    cement = make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18), hsn_code="2523")
    pipe = make_item(shop, "PVC pipe 1 inch", unit_key="pcs", gst_rate=rate(5))
    order = make_order(
        shop,
        supplier,
        [line(cement, "10", "372", discount="2.5"), line(pipe, "25", "84.35")],
        by=owner,
        notes="Deliver before noon.",
        terms="Payment within 30 days.",
    )
    order = _send(order, owner)
    text = _text(_render(order, caplog))

    for expected in (
        "Purchase order",
        order.number,
        "Shree Ganesh Traders",
        "12, Station Road",
        shop.gstin,
        "Mehta Steel",
        "Plot 4, GIDC",
        supplier.gstin,
        "DELIVER TO",  # small headings are in capitals
        "Cement OPC 53",
        "2523",
        "PVC pipe 1 inch",
        "2.5%",
        "18%",
        "5%",
        "CGST",
        "SGST",
        "TAX BY RATE",
        "Deliver before noon.",
        "Payment within 30 days.",
        "Tax shown is an estimate; the supplier's tax invoice is final.",
        "For Shree Ganesh Traders",
        "Authorised signatory",
        "Page 1 of 1",
    ):
        assert expected in text, expected
    assert "DRAFT" not in text
    # 10 x 372 less 2.5% = 3,627.00; 25 x 84.35 = 2,108.75. Tax 652.86 + 105.44.
    assert "₹3,627.00" in text
    assert "₹2,108.75" in text
    assert f"₹{order.grand_total:,.2f}" in text
    assert "Rupees" in text  # the amount in words


def test_a_draft_is_marked_and_has_no_number_yet(shop, owner, caplog):
    order = make_order(shop, by=owner)
    text = _text(_render(order, caplog))
    assert "DRAFT: not sent to the supplier" in text
    assert "Given when sent" in text


def test_a_cancelled_order_is_marked(shop, owner, caplog):
    order = _send(make_order(shop, by=owner), owner)
    order = orders.cancel(order=order, by=owner, reason="Supplier closed for Diwali.")
    assert "CANCELLED: do not supply" in _text(_render(order, caplog))


def test_a_sent_order_keeps_what_the_supplier_got(shop, owner, caplog):
    """Prints the snapshot taken when it was sent, not the supplier as it is now."""
    supplier = gst_supplier(shop, name="Mehta Steel")
    order = _send(make_order(shop, supplier, by=owner), owner)
    supplier_services.update_supplier(supplier=supplier, by=owner, name="Mehta Steel and Sons")
    order.refresh_from_db()
    text = _text(_render(order, caplog))
    assert "Mehta Steel" in text
    assert "Mehta Steel and Sons" not in text


def test_an_unregistered_supplier_gets_no_tax_columns(shop, owner, caplog):
    supplier = make_supplier(shop, name="Kanu Kirana", registration="unregistered")
    order = _send(make_order(shop, supplier, by=owner), owner)
    text = _text(_render(order, caplog))
    assert "No GST is added to this order." in text
    assert "TAX BY RATE" not in text
    assert "CGST" not in text


def test_another_state_prints_igst(shop, owner, caplog):
    supplier = make_supplier(
        shop, name="Rana Cement", registration="registered", gstin=fake_gstin("08"), state="08"
    )
    order = _send(make_order(shop, supplier, by=owner), owner)
    text = _text(_render(order, caplog))
    assert "IGST" in text
    assert "SGST" not in text


def test_typed_text_is_printed_as_text_not_markup(shop, owner, caplog):
    order = make_order(shop, by=owner, notes='<img src="http://example.com/x.png"> & <b>bold</b>')
    text = _text(_render(order, caplog))
    assert '<img src="http://example.com/x.png"> & <b>bold</b>' in text


def test_a_long_order_runs_onto_more_pages_with_page_numbers(shop, owner, caplog):
    items = [
        make_item(shop, f"Hinge brass {size} mm", unit_key="pcs", gst_rate=rate(18))
        for size in range(10, 70)
    ]
    order = make_order(shop, lines=[line(item, "5", "12.50") for item in items], by=owner)
    content = _render(order, caplog)
    _save_png(content, "po-pdf-draft-long")
    pages = _pages(content)
    assert pages >= 2
    text = _text(content)
    assert f"Page 1 of {pages}" in text
    assert f"Page {pages} of {pages}" in text
    assert text.count("S.No.") >= 2  # the column headings repeat on the next page


# --- Three languages, with a look at each ----------------------------------------------------


LANGUAGE_CASES = {
    "en": ("Shree Ganesh Traders", "Steel bar 12 mm", "સળિયો ૧૨ મીમી", "Purchase order"),
    "gu": ("શ્રી ગણેશ ટ્રેડર્સ", "Steel bar 12 mm", "ક્ષાર પ્રતિરોધક સળિયો", "ખરીદ ઓર્ડર"),
    "hi": ("श्री गणेश ट्रेडर्स", "Steel bar 12 mm", "क्षार रोधी त्रिकोण सरिया श्रेणी", "खरीद ऑर्डर"),
}


@pytest.mark.parametrize("language", ["en", "gu", "hi"])
def test_the_order_in_each_language(language, owner, caplog):
    """Gujarati and Hindi conjuncts (ક્ષ, શ્રી, क्ष, त्र, श्र) shape without missing glyphs.
    The PNG is for a person to look at; the text check covers the Latin parts, since
    pdftotext can't always give back Indic text in its typed order."""
    name, item_name, local_name, _title = LANGUAGE_CASES[language]
    shop = gst_business(name=name, address="12, Station Road", city="Anand", pin_code="388001")
    owner = make_member(shop, SystemRole.OWNER).user
    supplier = gst_supplier(shop, name="Mehta Steel", city="Vapi")
    bar = make_item(
        shop, item_name, unit_key="kg", gst_rate=rate(18), local_name=local_name, hsn_code="7214"
    )
    order = make_order(
        shop,
        supplier,
        [line(bar, "250", "61.40"), line(bar, "120.5", "59.75", discount="1")],
        by=owner,
        language=language,
        notes="Gate 2.",
    )
    order = _send(order, owner)
    content = _render(order, caplog)
    _save_png(content, f"po-pdf-{language}")
    text = _text(content)
    assert order.number in text
    assert "Steel bar 12 mm" in text
    assert f"₹{order.grand_total:,.2f}" in text
    if language == "en":
        assert "Purchase order" in text
    else:
        assert "Purchase order" not in text  # the labels are translated


# --- No network ------------------------------------------------------------------------------


def test_the_pdf_can_only_use_our_own_font_files():
    fetcher = pdf.LocalFiles(pdf.font_files())
    font = next(iter(pdf.font_files()))
    assert fetcher.fetch(font).read(4) == b"wOF2"
    for url in (
        "http://example.com/font.woff2",
        "https://example.com/logo.png",
        "file:///etc/passwd",
        font.replace("anek-latin-400", "../../settings"),
    ):
        with pytest.raises(ValueError):
            fetcher.fetch(url)


def test_page_numbers_survive_any_translation_text():
    assert pdf._css_string('Pa"ge \\ </style>') == '"Pa\\22 ge \\5c  \\3c /style>"'


# --- The page that hands it out --------------------------------------------------------------


def test_the_pdf_opens_in_the_browser_and_is_never_cached(client, shop, owner):
    order = _send(make_order(shop, by=owner), owner)
    client.force_login(owner)
    url = reverse("purchasing:order_pdf", args=[order.public_id])
    response = client.get(url)
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response["Content-Disposition"] == (
        f'inline; filename="{order.number.replace("/", "-")}.pdf"'
    )
    assert "no-store" in response["Cache-Control"]
    assert "private" in response["Cache-Control"]
    assert response.content.startswith(b"%PDF")

    download = client.get(url, {"download": "1"})
    assert download["Content-Disposition"].startswith("attachment;")


def test_a_draft_pdf_has_a_plain_file_name(client, shop, owner):
    order = make_order(shop, by=owner)
    client.force_login(owner)
    response = client.get(reverse("purchasing:order_pdf", args=[order.public_id]))
    assert response["Content-Disposition"] == 'inline; filename="draft-order.pdf"'


def test_the_order_page_offers_the_pdf(client, shop, owner):
    order = make_order(shop, by=owner)
    client.force_login(owner)
    page = client.get(reverse("purchasing:order_detail", args=[order.public_id]))
    url = reverse("purchasing:order_pdf", args=[order.public_id])
    assert f'href="{url}?download=1"' in page.content.decode()
    assert "Open PDF to print" in page.content.decode()


def test_someone_who_cant_see_orders_cant_get_the_pdf(client, shop, owner):
    order = make_order(shop, by=owner)
    staff = make_member(shop, SystemRole.STAFF).user
    client.force_login(staff)
    response = client.get(reverse("purchasing:order_pdf", args=[order.public_id]))
    assert response.status_code == 403


def test_the_snapshot_keeps_the_local_name(shop, owner):
    item = make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18), local_name="સિમેન્ટ")
    order = make_order(shop, lines=[line(item, "1", "370")], by=owner)
    with scope(business=shop):
        assert orders.snapshot(order)["lines"][0]["local_name"] == "સિમેન્ટ"
    assert D(order.grand_total) > 0
