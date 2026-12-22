"""Importing items and opening stock from Excel or CSV (Phase 3 step 8, D-047)."""

import io
import uuid
import zipfile
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django.utils import translation
from django_scopes import scope
from openpyxl import Workbook, load_workbook

from apps.accounts.tests.factories import UserFactory
from apps.businesses import audit, roles, services
from apps.businesses.models import AuditEvent
from apps.businesses.permissions import SystemRole
from apps.inventory import catalogue, importing, items
from apps.inventory.models import Category, ImportJob, Item, StockLevel
from apps.inventory.tests.factories import main_location, make_item

pytestmark = pytest.mark.django_db

START = reverse("inventory:import_start")


def _csv(text: str, name="items.csv") -> SimpleUploadedFile:
    return SimpleUploadedFile(name, text.encode("utf-8"))


def _xlsx(rows, name="items.xlsx") -> SimpleUploadedFile:
    book = Workbook()
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return SimpleUploadedFile(name, out.getvalue())


def _job(business, text, kind=ImportJob.Kind.ITEMS, by=None) -> ImportJob:
    return importing.create_job(business=business, by=by, kind=kind, upload=_csv(text))


def _problems(job) -> dict[int, list[str]]:
    return {row["row"]: row["problems"] for row in job.data["rows"] if row["problems"]}


def _client(business, role_key=None, permissions=None) -> tuple[Client, object]:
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
    return client, user


def _jobs(business):
    with scope(business=business):
        return list(ImportJob.objects.for_business(business))


def _names(business) -> list[str]:
    with scope(business=business):
        return sorted(Item.objects.for_business(business).values_list("name", flat=True))


# --- Reading the file -------------------------------------------------------------------


def test_reads_csv_with_a_bom_and_semicolons(business):
    job = _job(business, "\ufeffItem name;Unit;In stock now\nPVC pipe;pcs;12\n")
    assert job.good_count == 1
    assert job.data["rows"][0]["clean"]["opening_quantity"] == "12"


def test_reads_xlsx_and_numbers_from_excel(business):
    upload = _xlsx([["Item name", "Unit", "Usual purchase price"], ["Wire", "metre", 372.5]])
    job = importing.create_job(business=business, by=None, kind="items", upload=upload)
    assert job.good_count == 1
    assert job.data["rows"][0]["clean"]["purchase_price"] == "372.5"


@pytest.mark.parametrize("language", ["gu", "hi"])
def test_recognises_column_names_in_gujarati_and_hindi(business, language):
    with translation.override(language):
        headers = [str(importing.ITEM_COLUMNS[0].title), str(importing.ITEM_COLUMNS[3].title)]
    assert headers[0] != "Item name"  # really translated
    job = _job(business, f"{headers[0]},{headers[1]}\nPVC pipe,pcs\n")
    assert job.good_count == 1


def test_header_names_ignore_case_and_the_required_star(business):
    job = _job(business, "ITEM NAME *,unit\nPVC pipe,pcs\n")
    assert job.good_count == 1


def test_unknown_columns_are_listed_and_ignored(business):
    job = _job(business, "Item name,Unit,Colour\nPVC pipe,pcs,Blue\n")
    assert job.data["ignored"] == ["Colour"]
    assert job.good_count == 1


@pytest.mark.parametrize(
    ("upload", "message"),
    [
        (_csv("Unit\npcs\n"), "no “Item name” column"),
        (_csv(""), "The file is empty."),
        (_csv("Item name,Unit\n"), "no rows under them"),
        (SimpleUploadedFile("items.xls", b"\xd0\xcf\x11\xe0"), "Upload an Excel file (.xlsx)"),
        (SimpleUploadedFile("items.xlsx", b"not a zip"), "can't be read as Excel"),
        (
            SimpleUploadedFile("items.csv", "Item name,Unit\nપાઇપ,pcs\n".encode("utf-16")),
            "isn't UTF-8",
        ),
    ],
)
def test_a_file_that_cant_be_used_says_why(business, upload, message):
    with pytest.raises(importing.FileProblem) as caught:
        importing.create_job(business=business, by=None, kind="items", upload=upload)
    assert message in caught.value.message


def test_a_file_over_5_mb_is_refused(business):
    upload = _csv("Item name,Unit\n" + "x" * (importing.MAX_BYTES + 1))
    with pytest.raises(importing.FileProblem, match="bigger than 5 MB"):
        importing.read(upload)


def test_more_than_2000_rows_is_refused(business):
    rows = "".join(f"Item {n},pcs\n" for n in range(importing.MAX_ROWS + 1))
    with pytest.raises(importing.FileProblem, match="more than 2,000 rows"):
        _job(business, "Item name,Unit\n" + rows)


def test_2000_rows_is_fine(business):
    rows = "".join(f"Item {n},pcs\n" for n in range(importing.MAX_ROWS))
    job = _job(business, "Item name,Unit\n" + rows)
    assert job.good_count == importing.MAX_ROWS


def test_an_xlsx_with_an_xml_entity_attack_is_refused(business):
    """defusedxml stops openpyxl expanding entities ("billion laughs")."""
    upload = _xlsx([["Item name", "Unit"], ["PVC pipe", "pcs"]])
    source = zipfile.ZipFile(io.BytesIO(upload.read()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for entry in source.infolist():
            data = source.read(entry.filename)
            if entry.filename == "xl/worksheets/sheet1.xml":
                start = data.index(b"<worksheet")
                data = (
                    b'<?xml version="1.0"?>'
                    b'<!DOCTYPE worksheet [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;">]>'
                    + data[start:].replace(b">PVC pipe<", b">&b;<", 1)
                )
                assert b"&b;" in data
            target.writestr(entry, data)
    attack = SimpleUploadedFile("items.xlsx", out.getvalue())
    with pytest.raises(importing.FileProblem, match="can't be read as Excel"):
        importing.create_job(business=business, by=None, kind="items", upload=attack)


# --- Checking rows ----------------------------------------------------------------------


def test_row_problems_say_the_column_and_what_to_do(business):
    make_item(business, "Cement", code="C-1")
    with scope(business=business):
        archived = catalogue.create_category(business=business, by=None, name="Old")
        catalogue.archive_category(category=archived, by=None)
    job = _job(
        business,
        "Item name,Unit,Item code,Category,GST rate (%),HSN code,In stock now\n"
        "Pipe,kgs,,,,,\n"  # 2: unknown unit
        "Cement,pcs,,,,,\n"  # 3: name in use
        "Wire,pcs,C-1,,,,\n"  # 4: code in use
        "Tap,pcs,,Old,,,\n"  # 5: archived category
        "Bolt,pcs,,,7,,\n"  # 6: not a GST rate
        "Nut,pcs,,,12,,\n"  # 7: inactive rate
        "Hose,pcs,,,,12345,\n"  # 8: bad HSN
        "Valve,pcs,,,,,2.5\n"  # 9: part of a piece
        ",pcs,,,,,\n"  # 10: no name
        "Tap,box,,,,,\n",  # 11: same name as row 5
    )
    problems = _problems(job)
    assert "“kgs” isn't one of your units. Use one of:" in problems[2][0]
    assert problems[3] == ["Item name: already in use"]
    assert problems[4] == ["Item code: already in use"]
    assert "“Old” is archived" in problems[5][0]
    assert "“7” isn't a GST rate" in problems[6][0]
    assert "no longer used" in problems[7][0]
    assert problems[8][0].startswith("HSN code:")
    assert problems[9] == ["In stock now: Pieces are counted in whole numbers"]
    assert problems[10] == ["Item name: enter the item's name"]
    assert problems[11] == ["Item name: also in row 5"]
    assert job.good_count == 0
    assert job.bad_count == 10


def test_units_match_in_any_language_and_new_categories_are_listed(business):
    with translation.override("gu"):
        from apps.inventory.tests.factories import unit

        kg_in_gujarati = unit(business, "kg").label
    job = _job(
        business,
        f"Item name,Unit,Category\nRice,{kg_in_gujarati},Grains\nDal,KG,grains\nOil,litre,\n",
    )
    assert job.good_count == 3
    assert job.data["new_categories"] == ["Grains"]


def test_a_category_inside_another_matches_by_its_own_name(business, owner):
    plumbing = catalogue.create_category(business=business, by=None, name="Plumbing")
    pipes = catalogue.create_category(business=business, by=None, name="Pipes", parent=plumbing)
    job = _job(business, "Item name,Unit,Category\nElbow,pcs,pipes\nTee,pcs,Plumbing / Pipes\n")
    assert job.data["new_categories"] == []
    assert [row["clean"]["category"] for row in job.data["rows"]] == [pipes.pk, pipes.pk]
    assert importing.confirm(business=business, by=owner, job=job).added_count == 2


def test_indian_number_formats_are_understood(business):
    job = _job(business, 'Item name,Unit,Usual purchase price\nTractor,pcs,"₹ 1,25,000.50"\n')
    assert job.data["rows"][0]["clean"]["purchase_price"] == "125000.50"


# --- Confirming -------------------------------------------------------------------------


def test_confirm_adds_good_rows_skips_bad_ones_and_records_one_event(business, owner):
    job = _job(
        business,
        "Item name,Unit,Category,In stock now,Usual purchase price\n"
        "Rice,kg,Grains,25.5,40\n"
        "Pipe,kgs,,,\n"
        "Dal,kg,grains,,\n",
        by=owner,
    )
    job = importing.confirm(business=business, by=owner, job=job)
    assert job.status == ImportJob.Status.DONE
    assert (job.added_count, job.bad_count) == (2, 1)
    assert _names(business) == ["Dal", "Rice"]
    with scope(business=business):
        assert Category.objects.for_business(business).filter(name="Grains").count() == 1
        rice = Item.objects.for_business(business).get(name="Rice")
        assert rice.category.name == "Grains"
        level = StockLevel.objects.get(item=rice, location=main_location(business))
        assert level.quantity == D("25.5")
        assert rice.average_cost == D("40.00")
        event = AuditEvent.objects.for_business(business).get(action="import.items")
    assert event.target_label == "items.csv"
    assert event.changes == {"rows_added": [None, 2], "rows_skipped": [None, 1]}
    assert audit.describe(event) == "Imported items from items.csv"
    assert audit.change_lines(event) == ["Rows added: 2", "Rows skipped: 1"]


def test_confirming_twice_adds_the_rows_once(business, owner):
    job = _job(business, "Item name,Unit\nRice,kg\n")
    importing.confirm(business=business, by=owner, job=job)
    importing.confirm(business=business, by=owner, job=job)
    assert _names(business) == ["Rice"]


def test_a_row_that_fails_at_confirm_is_skipped_with_a_reason(business, owner):
    job = _job(business, "Item name,Unit\nRice,kg\nDal,kg\n")
    make_item(business, "Rice", unit_key="kg")  # someone added it after the preview
    job = importing.confirm(business=business, by=owner, job=job)
    assert (job.added_count, job.bad_count) == (1, 1)
    assert _problems(job)[2][0].startswith("Not added: ")
    assert _names(business) == ["Dal", "Rice"]


def test_a_cancelled_job_cant_be_confirmed(business, owner):
    job = _job(business, "Item name,Unit\nRice,kg\n")
    importing.cancel(business=business, by=owner, job=job)
    job = importing.confirm(business=business, by=owner, job=job)
    assert job.status == ImportJob.Status.CANCELLED
    assert _names(business) == []


# --- Opening stock ----------------------------------------------------------------------


def test_opening_stock_by_code_or_name_at_a_location(business, owner):
    rice = make_item(business, "Rice", unit_key="kg", code="R-1")
    pipe = make_item(business, "Pipe")
    godown = catalogue.create_location(business=business, by=None, name="Godown")
    job = _job(
        business,
        "Item code or name,Quantity,Location,Cost per unit\n"
        "r-1,10.5,,42\n"
        "pipe,3,Godown,\n"
        "Pipe,1.5,,\n"  # part of a piece
        "Rice,2,godown,\n"
        "Rice,1,,\n"  # same item + location as row 2
        "Soap,1,,\n"  # unknown item
        "Rice,1,Shop,\n",  # unknown location
        kind=ImportJob.Kind.OPENING_STOCK,
    )
    problems = _problems(job)
    assert set(problems) == {4, 6, 7, 8}
    assert "same item and location as row 2" in problems[6][0]
    job = importing.confirm(business=business, by=owner, job=job)
    assert job.added_count == 3
    with scope(business=business):
        assert StockLevel.objects.get(item=rice, location=main_location(business)).quantity == D(
            "10.5"
        )
        assert StockLevel.objects.get(item=rice, location=godown).quantity == D(2)
        assert StockLevel.objects.get(item=pipe, location=godown).quantity == D(3)
        assert Item.objects.get(pk=rice.pk).average_cost == D("42.00")
        events = AuditEvent.objects.for_business(business)
        assert events.filter(action="import.opening_stock").exists()


def test_opening_stock_refuses_archived_items(business):
    item = make_item(business, "Rice", unit_key="kg")
    with scope(business=business):
        items.archive_item(item=item, by=None)
    job = _job(business, "Item code or name,Quantity\nRice,5\n", kind=ImportJob.Kind.OPENING_STOCK)
    assert "archived" in _problems(job)[2][0]


# --- Files to download ------------------------------------------------------------------


def test_template_has_the_columns_and_how_to_fill_it_in(business):
    book = load_workbook(io.BytesIO(importing.template(business, ImportJob.Kind.ITEMS)))
    first, help_sheet = book.worksheets
    assert [c.value for c in first[1]][:2] == ["Item name", "Name in Gujarati or Hindi"]
    text = " ".join(str(c.value) for row in help_sheet.iter_rows() for c in row if c.value)
    assert "Units" in text
    assert "kg" in text
    assert "18, 40" in text


def test_a_filled_template_imports(business):
    book = load_workbook(io.BytesIO(importing.template(business, ImportJob.Kind.ITEMS)))
    titles = [c.value for c in book.active[1]]
    row = {"Item name": "Rice", "Unit": "kg", "In stock now": 5}
    book.active.append([row.get(title) for title in titles])
    out = io.BytesIO()
    book.save(out)
    upload = SimpleUploadedFile("items.xlsx", out.getvalue())
    job = importing.create_job(business=business, by=None, kind="items", upload=upload)
    assert job.good_count == 1


def test_bad_rows_file_has_the_rows_and_the_problem(business):
    job = _job(business, "Item name,Unit,Notes\nPipe,kgs\n=cmd,pcs,x\n=cmd,pcs,y\n")
    sheet = load_workbook(io.BytesIO(importing.bad_rows(job))).active
    rows = [[c.value for c in row] for row in sheet.iter_rows()]
    assert rows[0] == ["Item name", "Unit", "Notes", "Problem"]
    assert rows[1][:3] == ["Pipe", "kgs", None]  # short row padded, problem in its column
    assert "isn't one of your units" in rows[1][3]
    assert rows[2][0] == "=cmd"
    assert sheet.cell(row=3, column=1).data_type == "s"  # text, never a formula


# --- Pages ------------------------------------------------------------------------------


def test_upload_preview_confirm_through_the_pages(business):
    client, _user = _client(business, SystemRole.MANAGER)
    page = client.get(START)
    assert page.status_code == 200
    assert 'enctype="multipart/form-data"' in page.text
    response = client.post(
        START, {"kind": "items", "file": _csv("Item name,Unit\nRice,kg\nPipe,kgs\nDal,kg\n")}
    )
    assert response.status_code == 302
    preview = client.get(response.url)
    assert "2 rows are ready to add." in preview.text
    assert "1 row has a problem and will be skipped." in preview.text
    assert "Add 2 items" in preview.text
    assert "Row 3" in preview.text
    [job] = _jobs(business)
    done = client.post(reverse("inventory:import_confirm", args=[job.public_id]), follow=True)
    assert "Added 2 items." in done.text
    assert "1 row was skipped." in done.text
    assert _names(business) == ["Dal", "Rice"]
    download = client.get(reverse("inventory:import_bad_rows", args=[job.public_id]))
    assert download["Content-Disposition"] == 'attachment; filename="rows-to-fix.xlsx"'


def test_a_bad_file_shows_the_problem_on_the_form(business):
    client, _user = _client(business, SystemRole.OWNER)
    response = client.post(START, {"kind": "items", "file": _csv("Unit\npcs\n")})
    assert response.status_code == 200
    assert "The file has no “Item name” column." in response.text
    assert _jobs(business) == []


def test_cancel_adds_nothing(business):
    client, _user = _client(business, SystemRole.OWNER)
    job = _job(business, "Item name,Unit\nRice,kg\n")
    response = client.post(reverse("inventory:import_cancel", args=[job.public_id]), follow=True)
    assert "Nothing was added." in response.text
    assert _names(business) == []


def test_opening_stock_needs_stock_adjust(business):
    client, _user = _client(business, permissions=["items.view", "items.manage"])
    page = client.get(START)
    assert "Template for opening stock" not in page.text
    assert 'type="hidden" name="kind"' in page.text
    refused = client.post(
        START, {"kind": "opening_stock", "file": _csv("Item code or name,Quantity\nRice,1\n")}
    )
    assert "Select a valid choice" in refused.text
    template = reverse("inventory:import_template", args=["opening_stock"])
    assert client.get(template).status_code == 403
    job = _job(business, "Item code or name,Quantity\nRice,1\n", kind=ImportJob.Kind.OPENING_STOCK)
    assert client.get(reverse("inventory:import_preview", args=[job.public_id])).status_code == 403


def test_staff_cant_import(business):
    client, _user = _client(business, SystemRole.STAFF)
    assert client.get(START).status_code == 403


def test_templates_download_in_the_readers_language(business):
    client, _user = _client(business, SystemRole.OWNER)
    response = client.get(
        reverse("inventory:import_template", args=["items"]), HTTP_ACCEPT_LANGUAGE="hi"
    )
    assert response["Content-Disposition"] == 'attachment; filename="items-template.xlsx"'
    assert load_workbook(io.BytesIO(response.content)).active.max_row == 1
    assert client.get(reverse("inventory:import_template", args=["other"])).status_code == 404


def test_the_items_list_links_to_import_for_managers_only(business):
    manager, _user = _client(business, SystemRole.MANAGER)
    staff, _user = _client(business, SystemRole.STAFF)
    items_url = reverse("inventory:item_list")
    assert START in manager.get(items_url).text
    assert START not in staff.get(items_url).text


def test_opening_stock_preview_and_done_pages(business):
    make_item(business, "Rice", unit_key="kg")
    client, _user = _client(business, SystemRole.OWNER)
    job = _job(business, "Item code or name,Quantity\nRice,5\n", kind=ImportJob.Kind.OPENING_STOCK)
    preview = client.get(reverse("inventory:import_preview", args=[job.public_id]))
    assert "Add opening stock for 1 row" in preview.text
    done = client.post(reverse("inventory:import_confirm", args=[job.public_id]), follow=True)
    assert "Added opening stock from 1 row." in done.text
    with scope(business=business):
        level = StockLevel.objects.for_business(business).get(item__name="Rice")
    assert level.quantity == D(5)
