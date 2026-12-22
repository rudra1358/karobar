"""Downloading the items list as CSV or Excel (Phase 3 step 7)."""

import csv
import io
import uuid
from decimal import Decimal as D

import pytest
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation
from openpyxl import load_workbook

from apps.accounts.tests.factories import UserFactory
from apps.businesses import roles, services
from apps.businesses.permissions import SystemRole
from apps.gst.models import GstRate
from apps.inventory import catalogue, stock
from apps.inventory.tests.factories import main_location, make_item

pytestmark = pytest.mark.django_db

CSV = reverse("inventory:item_export", args=["csv"])
XLSX = reverse("inventory:item_export", args=["xlsx"])


def _client(business, role_key=None, permissions=None) -> Client:
    user = UserFactory()
    if permissions is not None:
        role = roles.create_role(
            business=business, name=f"R {uuid.uuid4().hex[:6]}", permissions=permissions, by=None
        )
    else:
        role = services.system_role(business, role_key)
    services.add_member(business=business, user=user, role=role)
    client = Client()
    client.force_login(user)
    return client


def _csv_rows(response) -> list[dict]:
    text = response.content.decode("utf-8")
    assert text.startswith("\ufeff")  # the BOM, so Excel reads Gujarati and Hindi
    return list(csv.DictReader(io.StringIO(text[1:])))


def _sheet(response):
    return load_workbook(io.BytesIO(response.content)).active


@pytest.fixture
def cement(business):
    item = make_item(
        business,
        "Cement OPC 53",
        unit_key="bag",
        local_name="સિમેન્ટ",
        reorder_level=D(100),
        purchase_price=D("372.50"),
        hsn_code="2523",
        gst_rate=GstRate.objects.get(rate=18),
    )
    stock.stock_in(
        business=business,
        by=None,
        item=item,
        location=main_location(business),
        quantity=D(86),
        unit_cost=D(372),
    )
    return item


def test_the_owner_gets_every_column_as_csv(owner_client, cement):
    response = owner_client.get(CSV)
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert response["Content-Disposition"].startswith('attachment; filename="items-')
    (row,) = _csv_rows(response)
    assert row == {
        "Item code": "ITEM-0001",
        "Item name": "Cement OPC 53",
        "Name in Gujarati or Hindi": "સિમેન્ટ",
        "Category": "",
        "Unit": "bag",
        "In stock": "86",
        "Stock status": "Low",
        "Reorder level": "100",
        "Usual order quantity": "0",
        "Usual purchase price": "372.5",
        "Average cost": "372",
        "Stock value": "31992",
        "HSN code": "2523",
        "GST rate (%)": "18",
        "Notes": "",
    }


def test_excel_has_numbers_not_text(owner_client, cement):
    sheet = _sheet(owner_client.get(XLSX))
    header = [cell.value for cell in sheet[1]]
    values = dict(zip(header, [cell.value for cell in sheet[2]], strict=True))
    assert values["In stock"] == 86
    assert values["Stock value"] == 31992
    assert sheet["A1"].font.bold
    assert sheet.freeze_panes == "A2"


def test_staff_get_quantities_but_no_money(business, cement):
    client = _client(business, SystemRole.STAFF)
    (row,) = _csv_rows(client.get(CSV))
    assert row["In stock"] == "86"
    for column in ("Usual purchase price", "Average cost", "Stock value"):
        assert column not in row


def test_without_stock_view_there_are_no_quantities(business, cement):
    client = _client(business, permissions=["items.view"])
    (row,) = _csv_rows(client.get(CSV))
    assert "In stock" not in row and "Stock status" not in row


def test_the_filters_in_use_apply_to_the_file(owner_client, business, cement):
    wire = make_item(business, "Plenty of wire")  # in stock, no reorder level: never low
    stock.stock_in(
        business=business, by=None, item=wire, location=main_location(business), quantity=D(5)
    )
    rows = _csv_rows(owner_client.get(CSV, {"stock": "low"}))
    assert [r["Item name"] for r in rows] == ["Cement OPC 53"]
    rows = _csv_rows(owner_client.get(CSV, {"q": "wire"}))
    assert [r["Item name"] for r in rows] == ["Plenty of wire"]


def test_a_location_filter_names_the_column(owner_client, business, cement):
    godown = catalogue.create_location(business=business, by=None, name="Godown")
    (row,) = _csv_rows(owner_client.get(CSV, {"location": str(godown.public_id)}))
    assert row["In stock at Godown"] == "0"


@pytest.mark.parametrize("name", ['=HYPERLINK("http://x")', "+1+1", "-2+3", "@SUM(A1)"])
def test_text_that_looks_like_a_formula_stays_text(owner_client, business, name):
    make_item(business, name)
    (row,) = _csv_rows(owner_client.get(CSV))
    assert row["Item name"] == "'" + name
    cell = _sheet(owner_client.get(XLSX))["B2"]
    assert (cell.value, cell.data_type) == (name, "s")


def test_headers_are_in_the_readers_language(business, cement):
    client = _client(business, SystemRole.OWNER)
    client.cookies["django_language"] = "gu"
    header = next(csv.reader(io.StringIO(client.get(CSV).content.decode("utf-8")[1:])))
    with translation.override("gu"):
        expected = translation.gettext("Item name")
    assert header[1] == expected != "Item name"


def test_an_unknown_file_type_is_not_found(owner_client):
    assert owner_client.get(reverse("inventory:item_export", args=["pdf"])).status_code == 404


def test_the_download_takes_the_same_queries_for_3_items_or_30(owner_client, business):
    pipes = catalogue.create_category(business=business, by=None, name="Pipes")

    def count(url):
        with CaptureQueriesContext(connection) as captured:
            owner_client.get(url)
        return len(captured)

    for n in range(3):
        make_item(business, f"Item {n}", category=pipes, gst_rate=GstRate.objects.get(rate=18))
    count(CSV)
    few = (count(CSV), count(XLSX))
    for n in range(3, 30):
        make_item(business, f"Item {n}", category=pipes, gst_rate=GstRate.objects.get(rate=18))
    assert (count(CSV), count(XLSX)) == few


def test_the_list_page_links_to_both_files_with_its_filters(owner_client, cement):
    html = owner_client.get(reverse("inventory:item_list"), {"stock": "low"}).content.decode()
    assert f'href="{XLSX}?stock=low"' in html and f'href="{CSV}?stock=low"' in html
