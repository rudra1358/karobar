"""Import items, opening stock or suppliers from an Excel or CSV file (brief 8.3, D-042).

Three stages:
1. read(): the file becomes rows of text. Only .xlsx and .csv, at most 5 MB and 2,000
   rows. openpyxl reads .xlsx through defusedxml (installed for this), so a hostile
   file can't use XML tricks. The file itself is never stored.
2. create_job(): every row is checked, nothing is saved yet. The ImportJob keeps each
   row's text, its checked values and its problems, for the preview page.
3. confirm(): the good rows are added, each in its own savepoint, so a row that fails
   now (someone added the same item a minute ago) is skipped without spoiling the rest.
   The job row is locked first, so two taps on Confirm add the rows once.

Column names are recognised in English, Gujarati and Hindi, whatever the reader's
language, and unknown columns are ignored (and listed on the preview).

Each kind of import is a `Kind` in `kinds()`: its columns, its row checker, how a good
row is added, and a few words for the files and pages. Suppliers' kind lives in
apps/suppliers/importing.py and is added there, so this engine doesn't import suppliers
code at the top (that would be a circular import: suppliers code uses this module).
"""

import csv
import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from functools import cache

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django_scopes import scope
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from apps.businesses import audit
from apps.core.forms import NumberField
from apps.core.search import normalize
from apps.gst.hsn import clean_hsn
from apps.gst.models import GstRate, format_rate

from . import catalogue, items, stock
from .models import Category, ImportJob, Item, Location, Unit

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
MAX_SCANNED = 10 * MAX_ROWS  # stop reading a sheet with endless empty rows
LANGUAGES = ("en", "gu", "hi")


class FileProblem(Exception):
    """The whole file can't be used. The message says what to do."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Column:
    key: str
    title: object  # lazy: the header, in the reader's language
    required: bool = False
    hint: object = ""  # for the template's instructions sheet


ITEM_COLUMNS = (
    Column("name", gettext_lazy("Item name"), True, gettext_lazy("As you say it at the counter.")),
    Column("local_name", gettext_lazy("Name in Gujarati or Hindi")),
    Column(
        "code",
        gettext_lazy("Item code"),
        hint=gettext_lazy("Leave empty and we'll make one, like ITEM-0012."),
    ),
    Column("unit", gettext_lazy("Unit"), True, gettext_lazy("One of the units listed below.")),
    Column(
        "category",
        gettext_lazy("Category"),
        hint=gettext_lazy("A new category name is added as a new category."),
    ),
    Column("hsn_code", gettext_lazy("HSN code"), hint=gettext_lazy("4, 6 or 8 digits.")),
    Column("gst_rate", gettext_lazy("GST rate (%)"), hint=gettext_lazy("Like 18 or 5.")),
    Column(
        "purchase_price",
        gettext_lazy("Usual purchase price"),
        hint=gettext_lazy("Per unit, before GST."),
    ),
    Column("reorder_level", gettext_lazy("Reorder level")),
    Column("reorder_quantity", gettext_lazy("Usual order quantity")),
    Column(
        "opening_quantity",
        gettext_lazy("In stock now"),
        hint=gettext_lazy("Saved as opening stock at the main location."),
    ),
    Column("notes", gettext_lazy("Notes")),
)

STOCK_COLUMNS = (
    Column(
        "item",
        gettext_lazy("Item code or name"),
        True,
        gettext_lazy("The item must already be in the items list."),
    ),
    Column("quantity", gettext_lazy("Quantity"), True),
    Column(
        "location",
        gettext_lazy("Location"),
        hint=gettext_lazy("Leave empty for the main location."),
    ),
    Column(
        "unit_cost",
        gettext_lazy("Cost per unit"),
        hint=gettext_lazy("Before GST. Sets the item's average cost."),
    ),
    Column("note", gettext_lazy("Note")),
)


@dataclass(frozen=True)
class Kind:
    """One kind of import."""

    columns: tuple[Column, ...]
    checker: Callable  # checker(business) -> an object with check(row, values)
    add: Callable  # add(business, by, clean, made_categories) adds one good row
    action: str  # the Activity log action for the whole import
    sheet_title: object  # lazy: the template's first sheet
    help_rows: Callable  # help_rows(business) -> extra rows for the "How to fill it in" sheet
    describe: Callable  # describe(values) -> (label, [details]) for the preview page


@cache
def kinds() -> dict[str, Kind]:
    from apps.suppliers.importing import SUPPLIERS  # see the module docstring

    return {
        ImportJob.Kind.ITEMS: Kind(
            ITEM_COLUMNS,
            lambda business: ItemChecker(business),
            lambda *args: _add_item(*args),
            "import.items",
            gettext_lazy("Items"),
            lambda business: _item_help(business),
            lambda values: _describe_item(values),
        ),
        ImportJob.Kind.OPENING_STOCK: Kind(
            STOCK_COLUMNS,
            lambda business: StockChecker(business),
            lambda *args: _add_stock(*args),
            "import.opening_stock",
            gettext_lazy("Opening stock"),
            lambda business: _stock_help(business),
            lambda values: (
                values.get("item", ""),
                [values.get("quantity", ""), values.get("location", "")],
            ),
        ),
        ImportJob.Kind.SUPPLIERS: SUPPLIERS,
    }


def _key(text) -> str:
    return normalize(str(text).replace("*", ""))


def _header_keys(columns) -> dict[str, str]:
    """Every way a column's header may be written: its title in each language."""
    found = {}
    for language in LANGUAGES:
        with translation.override(language):
            for column in columns:
                found.setdefault(_key(column.title), column.key)
    return found


# --- 1. Reading the file ----------------------------------------------------------------


def read(upload) -> list[list[str]]:
    """The file's rows as lists of text, empty rows left out (the first is the header)."""
    name = (upload.name or "").lower()
    if upload.size > MAX_BYTES:
        raise FileProblem(_("The file is bigger than 5 MB. Split it into smaller files."))
    if name.endswith(".xlsx"):
        rows = _xlsx_rows(upload)
    elif name.endswith(".csv"):
        rows = _csv_rows(upload)
    else:
        raise FileProblem(_("Upload an Excel file (.xlsx) or a CSV file."))
    found = []
    for scanned, row in enumerate(rows):
        if scanned > MAX_SCANNED:
            break
        cells = [_text(value) for value in row]
        if any(cells):
            found.append(cells)
            if len(found) > MAX_ROWS + 1:  # + the header row
                raise FileProblem(
                    _("The file has more than %(limit)s rows. Split it into smaller files.")
                    % {"limit": f"{MAX_ROWS:,}"}
                )
    return found


def _xlsx_rows(upload):
    try:
        book = load_workbook(upload, read_only=True, data_only=True)
        sheet = book.worksheets[0]
        yield from sheet.iter_rows(values_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, IndexError) as error:
        # Not a real .xlsx, damaged, or XML that defusedxml refused (it raises ValueError).
        raise FileProblem(
            _("This file can't be read as Excel. Save it again as .xlsx, or as CSV UTF-8.")
        ) from error


def _csv_rows(upload):
    raw = upload.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise FileProblem(
            _("This CSV file isn't UTF-8. In Excel, save it as “CSV UTF-8” and upload it again.")
        ) from error
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return csv.reader(io.StringIO(text), dialect)


def _text(value) -> str:
    """A cell as text. Excel gives numbers as int or float; 372.5 stays "372.5"."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, float):
        number = Decimal(str(value))
        return (
            f"{number.normalize():f}" if number != number.to_integral_value() else str(int(value))
        )
    if isinstance(value, datetime | date):
        return value.strftime("%d/%m/%Y")
    return " ".join(str(value).split())


# --- 2. Checking every row --------------------------------------------------------------


def _number(text: str, places: int, *, positive=False, signed=False) -> Decimal:
    """`positive`: more than 0. `signed`: may be below 0 (an amount owed either way)."""
    field = NumberField(
        max_digits=14,
        decimal_places=places,
        min_value=None if signed else Decimal("0.001") if positive else Decimal(0),
        error_messages={
            "invalid": _("enter a number, like 12 or 12.5"),
            "min_value": _("enter more than 0") if positive else _("enter 0 or more"),
            "max_decimal_places": _("use at most %(places)s digits after the point")
            % {"places": places},
            "max_digits": _("this number is too big"),
            "max_whole_digits": _("this number is too big"),
        },
    )
    return field.clean(text)


class _Checker:
    """Checks rows against the business's units, categories, items and locations,
    loaded once (not once per row), and remembers names seen earlier in the file."""

    def __init__(self, business):
        self.business = business
        self.problems: list[str] = []

    def problem(self, column: str, text: str) -> None:
        self.problems.append(f"{column}: {text}")

    def number(self, values, key, title, places, *, positive=False, signed=False, unit=None):
        text = values.get(key, "")
        if not text:
            return None
        try:
            value = _number(text, places, positive=positive, signed=signed)
        except ValidationError as error:
            self.problem(title, error.messages[0])
            return None
        if unit is not None and not unit.allows_decimal and value != value.to_integral_value():
            self.problem(
                title,
                _("%(unit)s are counted in whole numbers") % {"unit": unit.label},
            )
            return None
        return value


class ItemChecker(_Checker):
    def __init__(self, business):
        super().__init__(business)
        units = list(Unit.objects.for_business(business).filter(is_archived=False))
        self.units: dict[str, Unit] = {}
        for language in LANGUAGES:
            with translation.override(language):
                for unit in units:
                    for text in (unit.label, unit.short, unit.system_key):
                        if text:
                            self.units.setdefault(_key(text), unit)
        self.unit_names = ", ".join(unit.short for unit in units)
        categories = list(Category.objects.for_business(business).select_related("parent"))
        self.categories = {}
        self.archived_categories = set()
        for category in categories:
            # Category names are unique in a business, so "Pipes" alone finds
            # "Plumbing / Pipes" too.
            names = {_key(str(category)), _key(category.name)}
            for name in names:
                if category.is_archived:
                    self.archived_categories.add(name)
                else:
                    self.categories.setdefault(name, category)
        known = Item.objects.for_business(business).values_list("name", "code", "is_archived")
        self.names = {name.casefold(): archived for name, _code, archived in known}
        self.codes = {code.casefold(): archived for _name, code, archived in known}
        self.rates = {rate.rate: rate for rate in GstRate.objects.all()}
        self.rate_names = ", ".join(
            format_rate(rate.rate) for rate in self.rates.values() if rate.is_active
        )
        self.seen_names: dict[str, int] = {}
        self.seen_codes: dict[str, int] = {}
        self.new_categories: dict[str, str] = {}

    def check(self, row: int, values: dict[str, str]):
        self.problems = []
        titles = {column.key: str(column.title) for column in ITEM_COLUMNS}
        clean = {
            "name": values.get("name", ""),
            "local_name": values.get("local_name", ""),
            "code": values.get("code", ""),
            "notes": values.get("notes", "")[:2000],
        }
        self._unique(clean, "name", titles["name"], self.names, self.seen_names, row, 120)
        self._unique(clean, "code", titles["code"], self.codes, self.seen_codes, row, 30)
        if len(clean["local_name"]) > 120:
            self.problem(titles["local_name"], _("use at most 120 letters"))

        unit = None
        text = values.get("unit", "")
        if not text:
            self.problem(titles["unit"], _("enter the unit"))
        else:
            unit = self.units.get(_key(text))
            if unit is None:
                self.problem(
                    titles["unit"],
                    _("“%(text)s” isn't one of your units. Use one of: %(units)s")
                    % {"text": text, "units": self.unit_names},
                )
        clean["unit"] = unit.pk if unit else None

        clean["category"], clean["new_category"] = None, ""
        text = values.get("category", "")
        if text:
            category = self.categories.get(_key(text))
            if category is not None:
                clean["category"] = category.pk
            elif _key(text) in self.archived_categories:
                self.problem(
                    titles["category"],
                    _("“%(text)s” is archived. Restore it first, or leave this empty.")
                    % {"text": text},
                )
            elif "/" in text:
                self.problem(
                    titles["category"],
                    _("“%(text)s” isn't one of your categories") % {"text": text},
                )
            elif len(text) > 60:
                self.problem(titles["category"], _("use at most 60 letters"))
            else:
                clean["new_category"] = self.new_categories.setdefault(_key(text), text)

        try:
            clean["hsn_code"] = clean_hsn(values.get("hsn_code", ""))
        except ValidationError as error:
            self.problem(titles["hsn_code"], error.messages[0])

        clean["gst_rate"] = None
        text = values.get("gst_rate", "").replace("%", "").strip()
        if text:
            try:
                rate = self.rates.get(_number(text, 2))
            except ValidationError:
                rate = None
            if rate is None:
                self.problem(
                    titles["gst_rate"],
                    _("“%(text)s” isn't a GST rate. Use one of: %(rates)s")
                    % {"text": values["gst_rate"], "rates": self.rate_names},
                )
            elif not rate.is_active:
                self.problem(
                    titles["gst_rate"],
                    _("%(rate)s is no longer used. Use one of: %(rates)s")
                    % {"rate": rate.label, "rates": self.rate_names},
                )
            else:
                clean["gst_rate"] = rate.pk

        for key, places in (("purchase_price", 2),):
            value = self.number(values, key, titles[key], places)
            clean[key] = str(value) if value is not None else None
        for key in ("reorder_level", "reorder_quantity", "opening_quantity"):
            value = self.number(values, key, titles[key], 3, unit=unit)
            clean[key] = str(value) if value is not None else None
        return (None if self.problems else clean), self.problems

    def _unique(self, clean, key, title, existing, seen, row, longest):
        text = clean[key]
        if key == "name" and not text:
            self.problem(title, _("enter the item's name"))
            return
        if not text:
            return
        if len(text) > longest:
            self.problem(title, _("use at most %(count)s letters") % {"count": longest})
            return
        folded = text.casefold()
        if folded in existing:
            self.problem(
                title,
                _("an archived item already has it") if existing[folded] else _("already in use"),
            )
        elif folded in seen:
            self.problem(title, _("also in row %(row)s") % {"row": seen[folded]})
        else:
            seen[folded] = row


class StockChecker(_Checker):
    def __init__(self, business):
        super().__init__(business)
        found = Item.objects.for_business(business).select_related("unit")
        self.by_code, self.by_name = {}, {}
        for item in found:
            self.by_code[item.code.casefold()] = item
            self.by_name[item.name.casefold()] = item
        locations = list(Location.objects.for_business(business).order_by("-is_default", "name"))
        self.main = next(place for place in locations if place.is_default)
        self.locations = {place.name.casefold(): place for place in locations}
        self.location_names = ", ".join(p.name for p in locations if not p.is_archived)
        self.seen: dict[tuple[int, int], int] = {}

    def check(self, row: int, values: dict[str, str]):
        self.problems = []
        titles = {column.key: str(column.title) for column in STOCK_COLUMNS}
        text = values.get("item", "")
        item = self.by_code.get(text.casefold()) or self.by_name.get(text.casefold())
        if not text:
            self.problem(titles["item"], _("enter the item's code or name"))
        elif item is None:
            self.problem(
                titles["item"],
                _("no item has this code or name. Add the item first, or check the spelling."),
            )
        elif item.is_archived:
            self.problem(titles["item"], _("this item is archived. Restore it first."))
            item = None

        place = self.main
        text = values.get("location", "")
        if text:
            place = self.locations.get(text.casefold())
            if place is None or place.is_archived:
                self.problem(
                    titles["location"],
                    _("“%(text)s” isn't one of your locations. Use one of: %(places)s")
                    % {"text": text, "places": self.location_names},
                )

        if not values.get("quantity"):
            self.problem(titles["quantity"], _("enter the quantity"))
        quantity = self.number(
            values,
            "quantity",
            titles["quantity"],
            3,
            positive=True,
            unit=item.unit if item else None,
        )
        cost = self.number(values, "unit_cost", titles["unit_cost"], 2)
        if item is not None and place is not None:
            first = self.seen.setdefault((item.pk, place.pk), row)
            if first != row:
                self.problem(
                    titles["item"],
                    _("same item and location as row %(row)s. Put them in one row.")
                    % {"row": first},
                )
        if self.problems:
            return None, self.problems
        return {
            "item": item.pk,
            "location": place.pk,
            "quantity": str(quantity),
            "unit_cost": str(cost) if cost is not None else None,
            "note": values.get("note", "")[:200],
        }, []


def create_job(*, business, by, kind: str, upload) -> ImportJob:
    """Read and check the file; save nothing but the job (for the preview)."""
    spec = kinds()[kind]
    columns = spec.columns
    rows = read(upload)
    if not rows:
        raise FileProblem(_("The file is empty."))
    headers, body = rows[0], rows[1:]
    known = _header_keys(columns)
    keys = [known.get(_key(header)) if header else None for header in headers]
    keys = [key if key not in keys[:index] else None for index, key in enumerate(keys)]
    for column in columns:
        if column.required and column.key not in keys:
            raise FileProblem(
                _(
                    "The file has no “%(column)s” column. Download the template and "
                    "copy your rows into it."
                )
                % {"column": column.title}
            )
    if not body:
        raise FileProblem(_("The file has column names but no rows under them."))
    with scope(business=business):
        checker = spec.checker(business)
        checked = []
        for number, cells in enumerate(body, start=2):
            values = {
                key: cells[index] if index < len(cells) else ""
                for index, key in enumerate(keys)
                if key
            }
            clean, problems = checker.check(number, values)
            checked.append({"row": number, "raw": cells, "clean": clean, "problems": problems})
        good = sum(1 for row in checked if row["clean"] is not None)
        new_categories = sorted(getattr(checker, "new_categories", {}).values(), key=str.casefold)
        return ImportJob.objects.create(
            business=business,
            created_by=by,
            kind=kind,
            file_name=(upload.name or "")[-200:],
            data={
                "headers": headers,
                "keys": keys,
                "ignored": [h for h, key in zip(headers, keys, strict=False) if h and not key],
                "new_categories": new_categories,
                "rows": checked,
            },
            good_count=good,
            bad_count=len(checked) - good,
        )


# --- 3. Adding the good rows ------------------------------------------------------------


@transaction.atomic
def confirm(*, business, by, job: ImportJob) -> ImportJob:
    """Add the good rows. Runs once per job, even if Confirm is tapped twice."""
    with scope(business=business):
        job = ImportJob.objects.for_business(business).select_for_update().get(pk=job.pk)
        if job.status != ImportJob.Status.PREVIEW:
            return job
        rows = job.data["rows"]
        spec = kinds()[job.kind]
        made_categories: dict[str, Category] = {}
        added = 0
        for row in rows:
            if row["clean"] is None:
                continue
            try:
                with transaction.atomic():  # a savepoint: one bad row doesn't undo the others
                    spec.add(business, by, row["clean"], made_categories)
                added += 1
            except ValidationError as error:
                row["clean"] = None
                row["problems"] = [_("Not added: %(reason)s") % {"reason": error.messages[0]}]
        job.data = {**job.data, "rows": rows}
        job.added_count = added
        job.bad_count = sum(1 for row in rows if row["clean"] is None)
        job.status = ImportJob.Status.DONE
        job.finished_at = timezone.now()
        job.updated_by = by
        job.save()
        audit.record(
            business,
            by,
            spec.action,
            target=job,
            label=job.file_name,
            changes={"rows_added": [None, added], "rows_skipped": [None, job.bad_count]},
        )
    return job


def _decimal(text):
    return Decimal(text) if text is not None else None


def _add_item(business, by, clean, made_categories) -> None:
    category = None
    if clean["category"]:
        category = Category.objects.for_business(business).get(pk=clean["category"])
    elif clean["new_category"]:
        name = clean["new_category"]
        category = made_categories.get(_key(name))
        if category is None:
            existing = Category.objects.for_business(business).filter(
                name__iexact=name, parent__isnull=True, is_archived=False
            )
            category = existing.first() or catalogue.create_category(
                business=business, by=by, name=name
            )
            made_categories[_key(name)] = category
    fields = {
        "local_name": clean["local_name"],
        "code": clean["code"],
        "category": category,
        "hsn_code": clean["hsn_code"],
        "gst_rate": GstRate.objects.get(pk=clean["gst_rate"]) if clean["gst_rate"] else None,
        "purchase_price": _decimal(clean["purchase_price"]),
        "reorder_level": _decimal(clean["reorder_level"]) or Decimal(0),
        "reorder_quantity": _decimal(clean["reorder_quantity"]) or Decimal(0),
        "notes": clean["notes"],
    }
    items.create_item(
        business=business,
        by=by,
        name=clean["name"],
        unit=Unit.objects.for_business(business).get(pk=clean["unit"]),
        opening_quantity=_decimal(clean["opening_quantity"]),
        **fields,
    )


def _add_stock(business, by, clean, _made_categories) -> None:
    found = Item.objects.for_business(business).select_related("unit")
    stock.opening_stock(
        business=business,
        by=by,
        item=found.get(pk=clean["item"]),
        location=Location.objects.for_business(business).get(pk=clean["location"]),
        quantity=Decimal(clean["quantity"]),
        unit_cost=_decimal(clean["unit_cost"]),
        note=clean["note"],
    )


def cancel(*, business, by, job: ImportJob) -> ImportJob:
    with transaction.atomic(), scope(business=business):
        job = ImportJob.objects.for_business(business).select_for_update().get(pk=job.pk)
        if job.status == ImportJob.Status.PREVIEW:
            job.status = ImportJob.Status.CANCELLED
            job.finished_at = timezone.now()
            job.updated_by = by
            job.save()
    return job


# --- Files people download --------------------------------------------------------------


def _book(headers, rows, *, widths=None) -> Workbook:
    book = Workbook()
    sheet = book.active
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for index, width in enumerate(widths or [18] * len(headers), start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = width
    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"  # never a formula (D-046)
    return book


def template(business, kind: str) -> bytes:
    """An empty sheet with the column names in the active language, and a second sheet
    that says what goes in each column, with this business's units and GST rates."""
    spec = kinds()[kind]
    columns = spec.columns
    book = _book([str(c.title) for c in columns], [], widths=[22] * len(columns))
    book.active.title = str(spec.sheet_title)[:31]
    help_sheet = book.create_sheet(_("How to fill it in")[:31])
    help_sheet.append([_("Column"), _("Needed?"), _("What to put in it")])
    for cell in help_sheet[1]:
        cell.font = Font(bold=True)
    for column in columns:
        needed = _("Yes") if column.required else _("No")
        help_sheet.append([str(column.title), needed, str(column.hint)])
    with scope(business=business):
        extra = spec.help_rows(business)
    if extra:
        help_sheet.append([])
        for row in extra:
            help_sheet.append(row)
    for letter, width in (("A", 28), ("B", 10), ("C", 60)):
        help_sheet.column_dimensions[letter].width = width
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def bad_rows(job: ImportJob) -> bytes:
    """The rows that weren't added, as they were in the file, with a Problem column, so
    they can be fixed and uploaded again."""
    headers = [*job.data["headers"], _("Problem")]
    width = len(job.data["headers"])
    rows = [
        [*row["raw"][:width], *[""] * (width - len(row["raw"])), "; ".join(row["problems"])]
        for row in job.data["rows"]
        if row["clean"] is None
    ]
    out = io.BytesIO()
    _book(headers, rows).save(out)
    return out.getvalue()


# --- The preview page -------------------------------------------------------------------


@dataclass(frozen=True)
class PreviewRow:
    row: int
    label: str  # the item's name (or, for opening stock, the code or name written)
    detail: str
    problems: list


def preview_rows(job: ImportJob) -> tuple[list[PreviewRow], list[PreviewRow]]:
    """(rows that can be added, rows with problems), each with a short description made
    from what the file says, in the reader's language."""
    keys = job.data.get("keys", [])
    good, bad = [], []
    for row in job.data["rows"]:
        raw = row["raw"]
        values = {key: raw[i] for i, key in enumerate(keys) if key and i < len(raw)}
        label, parts = kinds()[job.kind].describe(values)
        shown = PreviewRow(row["row"], label, " · ".join(p for p in parts if p), row["problems"])
        (good if row["clean"] is not None else bad).append(shown)
    return good, bad


def _describe_item(values) -> tuple[str, list[str]]:
    parts = [values.get("unit", ""), values.get("category", "")]
    if values.get("opening_quantity"):
        parts.append(_("In stock now: %(quantity)s") % {"quantity": values["opening_quantity"]})
    return values.get("name", ""), parts


def _item_help(business) -> list[list[str]]:
    units = Unit.objects.for_business(business).filter(is_archived=False)
    rates = GstRate.objects.filter(is_active=True).order_by("rate")
    return [
        [_("Units"), "", ", ".join(unit.short for unit in units)],
        [_("GST rates"), "", ", ".join(format_rate(rate.rate) for rate in rates)],
    ]


def _stock_help(business) -> list[list[str]]:
    places = Location.objects.for_business(business).filter(is_archived=False)
    return [[_("Locations"), "", ", ".join(place.name for place in places)]]
