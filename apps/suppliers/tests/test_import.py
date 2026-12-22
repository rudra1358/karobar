"""Importing suppliers from Excel or CSV (Phase 4 step 2, D-052)."""

import io
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import translation
from django_scopes import scope
from openpyxl import load_workbook

from apps.businesses.models import AuditEvent
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_member
from apps.inventory import importing
from apps.inventory.models import ImportJob
from apps.suppliers.models import Registration, Supplier
from apps.suppliers.tests.factories import fake_gstin, make_supplier

pytestmark = pytest.mark.django_db

HEADER = "Supplier name,Phone,GSTIN,State,City,Payment terms (days),Amount owed at the start\n"


def _job(business, text):
    upload = SimpleUploadedFile("suppliers.csv", text.encode("utf-8"))
    return importing.create_job(business=business, by=None, kind="suppliers", upload=upload)


def _problems(job):
    return {row["row"]: row["problems"] for row in job.data["rows"] if row["problems"]}


def test_good_rows_are_added_with_gst_from_the_gstin(business):
    gstin = fake_gstin("27")
    job = _job(
        business,
        HEADER
        + f'Mehta Steel,98123 40011,{gstin},,Mumbai,30,"12,500"\n'
        + "Ravi Transport,,,Gujarat,Rajkot,,-500\n",
    )
    assert (job.good_count, job.bad_count) == (2, 0)
    importing.confirm(business=business, by=None, job=job)
    with scope(business=business):
        mehta = Supplier.objects.for_business(business).get(name="Mehta Steel")
        ravi = Supplier.objects.for_business(business).get(name="Ravi Transport")
        event = AuditEvent.objects.get(action="import.suppliers")
    assert (mehta.registration, mehta.state, mehta.payment_days) == (
        Registration.REGISTERED,
        "27",
        30,
    )
    assert mehta.opening_balance == D("12500.00")
    assert str(mehta.phone) == "+919812340011"
    assert (ravi.registration, ravi.state, ravi.opening_balance) == (
        Registration.UNREGISTERED,
        "24",
        D("-500.00"),
    )
    assert event.changes == {"rows_added": [None, 2], "rows_skipped": [None, 0]}


def test_bad_rows_say_what_is_wrong(business):
    make_supplier(business, name="Mehta Steel")
    bad_gstin = fake_gstin()[:-1] + "0"
    job = _job(
        business,
        HEADER
        + "Mehta Steel,,,,,,\n"
        + f"Kiran Traders,12,{bad_gstin},Gujrat,,400,abc\n"
        + "Asha Paints,,,,,,\n"
        + "asha paints,,,,,,\n",
    )
    problems = _problems(job)
    assert problems[2] == ["Supplier name: a supplier with this name already exists."]
    assert [p.split(":")[0] for p in problems[3]] == [
        "Phone",
        "GSTIN",
        "State",
        "Payment terms (days)",
        "Amount owed at the start",
    ]
    assert problems[5] == ["Supplier name: same name as row 4."]
    assert (job.good_count, job.bad_count) == (1, 3)


def test_state_and_headers_in_gujarati(business):
    with translation.override("gu"):
        header = f"{translation.gettext('Supplier name')},{translation.gettext('State')}\n"
        state = str(translation.gettext("Maharashtra"))
    job = _job(business, header + f"Mehta Steel,{state}\n")
    assert job.good_count == 1
    importing.confirm(business=business, by=None, job=job)
    with scope(business=business):
        assert Supplier.objects.for_business(business).get().state == "27"


def test_the_template_has_the_supplier_columns(owner_client):
    response = owner_client.get(reverse("suppliers:import_template", args=["suppliers"]))
    book = load_workbook(io.BytesIO(response.content))
    headers = [cell.value for cell in book.worksheets[0][1]]
    assert headers[0] == "Supplier name" and "GSTIN" in headers


def test_the_pages_from_upload_to_added(owner_client, business):
    page = owner_client.get(reverse("suppliers:import_start"))
    assert "Template for suppliers" in page.text
    assert "Template for new items" not in page.text
    upload = SimpleUploadedFile("suppliers.csv", (HEADER + "Mehta Steel,,,,,,\n").encode())
    response = owner_client.post(
        reverse("suppliers:import_start"), {"kind": "suppliers", "file": upload}
    )
    with scope(business=business):
        job = ImportJob.objects.for_business(business).get()
    assert response.url == reverse("suppliers:import_preview", args=[job.public_id])
    preview = owner_client.get(response.url)
    assert "Add 1 supplier" in preview.text
    owner_client.post(reverse("suppliers:import_confirm", args=[job.public_id]))
    done = owner_client.get(reverse("suppliers:import_preview", args=[job.public_id]))
    assert "Added 1 supplier." in done.text and "Go to suppliers" in done.text


def test_an_items_kind_cannot_be_posted_on_the_supplier_page(owner_client, business):
    upload = SimpleUploadedFile("items.csv", b"Item name,Unit\nCement,pcs\n")
    response = owner_client.post(
        reverse("suppliers:import_start"), {"kind": "items", "file": upload}
    )
    assert response.status_code == 200
    with scope(business=business):
        assert not ImportJob.objects.for_business(business).exists()


def test_jobs_do_not_cross_between_stock_and_suppliers(owner_client, business):
    job = _job(business, HEADER + "Mehta Steel,,,,,,\n")
    stock_page = reverse("inventory:import_preview", args=[job.public_id])
    assert owner_client.get(stock_page).status_code == 404
    assert (
        owner_client.post(reverse("inventory:import_confirm", args=[job.public_id])).status_code
        == 404
    )


def test_a_manager_without_items_manage_still_imports_suppliers(client, business):
    manager = make_member(business, SystemRole.MANAGER).user
    client.force_login(manager)
    assert client.get(reverse("suppliers:import_start")).status_code == 200
