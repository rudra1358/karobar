"""Download the items list as CSV or Excel (brief 8.3), with the filters in use.

The columns depend on who downloads it, exactly like the page (D-038): no quantities
without stock.view, no prices or values without prices.purchase.view.

Two protections:
- Spreadsheet formulas. A cell that starts with = + - @ (or a tab or line break) can
  run as a formula when the file is opened ("CSV injection"). An item name typed as
  =HYPERLINK(...) must stay text. In CSV such text gets a leading apostrophe (OWASP's
  advice); in Excel the cell is stored as text, so it never becomes a formula.
- Excel and Gujarati/Hindi. A CSV file is UTF-8 with a byte-order mark (BOM), or
  Excel shows Gujarati and Hindi as garbage.

Numbers are written as numbers (no ₹, no commas), so they can be added up.
"""

import csv
import io
from dataclasses import dataclass
from decimal import Decimal

from django.utils.translation import gettext as _
from openpyxl import Workbook
from openpyxl.styles import Font

from . import item_list as listing

FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n")


@dataclass(frozen=True)
class Column:
    title: str
    value: object  # function: item -> cell value
    number_format: str = ""  # Excel only
    width: int = 14


def columns(seen: dict, filters: listing.Filters) -> list[Column]:
    money, quantity = "#,##0.00", "#,##0.###"
    cols = [
        Column(_("Item code"), lambda i: i.code),
        Column(_("Item name"), lambda i: i.name, width=36),
        Column(_("Name in Gujarati or Hindi"), lambda i: i.local_name, width=28),
        Column(_("Category"), lambda i: str(i.category) if i.category else "", width=22),
        Column(_("Unit"), lambda i: i.unit.short, width=8),
    ]
    if seen["show_stock"]:
        title = (
            _("In stock at %(place)s") % {"place": filters.location.name}
            if filters.location
            else _("In stock")
        )
        cols += [
            Column(title, lambda i: i.shown, quantity),
            Column(_("Stock status"), lambda i: _status_text(listing.status(i))),
        ]
    cols += [
        Column(_("Reorder level"), lambda i: i.reorder_level, quantity),
        Column(_("Usual order quantity"), lambda i: i.reorder_quantity, quantity),
    ]
    if seen["show_price"]:
        cols += [
            Column(_("Usual purchase price"), lambda i: i.purchase_price, money),
            Column(_("Average cost"), lambda i: i.average_cost, money),
        ]
    if seen["show_value"]:
        cols.append(Column(_("Stock value"), lambda i: _money(i.value), money))
    cols += [
        Column(_("HSN code"), lambda i: i.hsn_code, width=10),
        Column(_("GST rate (%)"), lambda i: i.gst_rate.rate if i.gst_rate else None, "0.##"),
        Column(_("Notes"), lambda i: i.notes, width=30),
    ]
    return cols


def _status_text(status: str) -> str:
    return {"out": _("Out of stock"), "low": _("Low")}.get(status, "")


def _money(value) -> Decimal:
    return value.quantize(Decimal("0.01"))


def _found(business, filters, language):
    return listing.items(business, filters, language=language).select_related("gst_rate")


def safe_text(value):
    """Text that a spreadsheet won't run as a formula (for CSV)."""
    if isinstance(value, str) and value.startswith(FORMULA_STARTS):
        return "'" + value
    return value


def to_csv(business, filters, seen, language) -> bytes:
    cols = columns(seen, filters)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([c.title for c in cols])
    for item in _found(business, filters, language):
        row = []
        for col in cols:
            value = col.value(item)
            if value is None:
                value = ""
            elif isinstance(value, Decimal):
                value = f"{value.normalize():f}"  # 2.500 -> 2.5, 10.000 -> 10
            row.append(safe_text(value))
        writer.writerow(row)
    return ("\ufeff" + out.getvalue()).encode("utf-8")


def to_xlsx(business, filters, seen, language) -> bytes:
    cols = columns(seen, filters)
    book = Workbook()
    sheet = book.active
    sheet.title = _("Items")[:31]
    sheet.append([c.title for c in cols])
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    for index, col in enumerate(cols, start=1):
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = col.width
    for item in _found(business, filters, language):
        sheet.append([col.value(item) for col in cols])
        for col, cell in zip(cols, sheet[sheet.max_row], strict=True):
            if isinstance(cell.value, str):
                cell.data_type = "s"  # text, even if it starts with "=": never a formula
            elif col.number_format and cell.value is not None:
                cell.number_format = col.number_format
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
