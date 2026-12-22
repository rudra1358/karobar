"""The purchase order as an A4 PDF (brief 8.5), made with WeasyPrint.

How it works: Django renders templates/purchasing/po_pdf.html to HTML, in the order's
own language, and WeasyPrint lays that HTML out on A4 pages (its CSS supports page size,
margins and "Page 1 of 2" counters). WeasyPrint runs in Docker, which has the Pango and
HarfBuzz libraries it needs for Gujarati and Hindi (D-019).

What goes on the page: a sent order prints its snapshot (what the supplier got, D-053),
so editing the supplier later doesn't change it. A draft prints as it is now, marked
"Draft".

Two lessons from Phase 1 (D-022, tests/test_dependencies.py):
- Fonts: one family name per script ("Anek Latin", "Anek Gujarati", "Anek Devanagari").
  The browser's single "Anek" family split by unicode-range prints wrong glyphs here.
- No network: `LocalFiles` gives WeasyPrint our own font files and nothing else, so a
  PDF can never fetch an address someone typed into a note.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path

from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.safestring import mark_safe
from django.utils.translation import gettext as _
from django_scopes import scope
from phonenumber_field.phonenumber import PhoneNumber
from weasyprint import HTML
from weasyprint.urls import URLFetcher, URLFetcherResponse

from apps.core.amount_words import rupees_in_words
from apps.core.formatting import format_phone
from apps.gst.states import get_state

from . import orders
from .models import OrderStatus, PurchaseOrder

SCRIPTS = ("latin", "gujarati", "devanagari")
# Not yet with the supplier: printed from the order as it is now, marked "Draft".
_UNSENT = (OrderStatus.DRAFT, OrderStatus.PENDING_APPROVAL, OrderStatus.APPROVED)
WEIGHTS = (400, 600, 700)


def _font_path(script: str, weight: int) -> Path:
    return Path(finders.find(f"fonts/anek-{script}-{weight}.woff2"))


@cache
def font_faces() -> tuple[dict, ...]:
    """One @font-face per script and weight; the template writes them out."""
    return tuple(
        {
            "family": f"Anek {script.title()}",
            "weight": weight,
            "url": _font_path(script, weight).as_uri(),
        }
        for script in SCRIPTS
        for weight in WEIGHTS
    )


def font_files() -> dict[str, Path]:
    """file:// address -> font file, for every face the PDF uses."""
    return {face["url"]: Path.from_uri(face["url"]) for face in font_faces()}


class LocalFiles(URLFetcher):
    """Hands WeasyPrint only the files listed; any other address is refused."""

    def __init__(self, files: dict[str, Path]):
        super().__init__(allowed_protocols=("file",))
        self._files = files

    def fetch(self, url, headers=None):
        path = self._files.get(url)
        if path is None:
            raise ValueError("Only the app's own files can be used in a PDF.")
        return URLFetcherResponse(
            url, body=path.read_bytes(), headers={"Content-Type": "font/woff2"}
        )


@dataclass
class Line:
    number: int
    item: str
    local_name: str
    hsn: str
    quantity: Decimal
    unit: str
    rate: Decimal
    discount_percent: Decimal
    gst_rate: Decimal
    taxable: Decimal
    tax: Decimal
    total: Decimal


@dataclass
class RateRow:
    gst_rate: Decimal
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal

    @property
    def tax(self) -> Decimal:
        return self.cgst + self.sgst + self.igst


def _money(value) -> Decimal:
    return Decimal(str(value or "0"))


def _by_rate(lines: list[Line], mode: str) -> list[RateRow]:
    """Taxable value and tax for each GST rate. CGST and SGST are each half of a line's
    tax: they are rounded on the line separately and so always equal (D-050)."""
    rows: dict[Decimal, RateRow] = {}
    for line in lines:
        row = rows.setdefault(line.gst_rate, RateRow(line.gst_rate, *(Decimal("0.00"),) * 4))
        row.taxable += line.taxable
        if mode == "igst":
            row.igst += line.tax
        elif mode in ("cgst_sgst", "cgst_utgst"):
            row.cgst += line.tax / 2
            row.sgst += line.tax / 2
    return sorted(rows.values(), key=lambda row: row.gst_rate)


def _state_name(code: str) -> str:
    state = get_state(code) if code else None
    return f"{state.name} ({state.code})" if state else ""


def _date(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


def _phone(text: str) -> str:
    return format_phone(PhoneNumber.from_string(text)) if text else ""


def _css_string(text: str) -> str:
    """Text as a CSS string, safe inside <style> (no quote, backslash or "<" left bare)."""
    escaped = "".join(f"\\{ord(ch):x} " if ch in '"\\<\n' else ch for ch in text)
    return f'"{escaped}"'


def page_counter() -> str:
    """CSS `content` for "Page 1 of 2", in the active language. The translation keeps
    the two placeholders and may put them anywhere."""
    text = _("Page %(page)s of %(pages)s")
    parts = []
    for piece in text.replace("%(pages)s", "\0pages\0").replace("%(page)s", "\0page\0").split("\0"):
        if piece in ("page", "pages"):
            parts.append(f"counter({piece})")
        elif piece:
            parts.append(_css_string(piece))
    return mark_safe(" ".join(parts))  # noqa: S308 - every piece is escaped above


def context(order: PurchaseOrder) -> dict:
    """Everything the PDF prints, from the snapshot (or the order now, for a draft)."""
    data = order.snapshot if order.status not in _UNSENT and order.snapshot else None
    if data is None:
        data = orders.snapshot(order)
    lines = [
        Line(
            number=number,
            item=line["item"],
            local_name=line.get("local_name", ""),
            hsn=line["hsn"],
            quantity=Decimal(line["quantity"]),
            unit=line["unit"],
            rate=_money(line["rate"]),
            discount_percent=Decimal(line["discount_percent"]),
            gst_rate=Decimal(line["gst_rate"]),
            taxable=_money(line["taxable"]),
            tax=_money(line["tax"]),
            total=_money(line["total"]),
        )
        for number, line in enumerate(data["lines"], start=1)
    ]
    totals = {key: _money(value) for key, value in data["totals"].items()}
    mode = data["tax_mode"]
    return {
        "order": order,
        "data": data,
        "draft": order.status in _UNSENT,
        "cancelled": order.status == OrderStatus.CANCELLED,
        "order_date": _date(data["order_date"]),
        "expected_date": _date(data["expected_date"]),
        "business_phone": _phone(data["business"]["phone"]),
        "supplier_phone": _phone(data["supplier"]["phone"]),
        "business_state": _state_name(data["business"]["state"]),
        "supplier_state": _state_name(data["supplier"]["state"]),
        "delivery_state": _state_name(data["deliver_to"]["state"]),
        "lines": lines,
        "by_rate": _by_rate(lines, mode),
        "mode": mode,
        "totals": totals,
        "has_discount": any(line.discount_percent for line in lines),
        "in_words": rupees_in_words(totals["grand_total"]),
        "fonts": font_faces(),
        "page_counter": page_counter(),
        "logo": None,  # the business logo comes with uploads (step 7)
    }


def file_name(order: PurchaseOrder) -> str:
    """ "PO-2026-27-0001.pdf"; a draft is "draft-order.pdf"."""
    if not order.number:
        return "draft-order.pdf"
    return f"{order.number.replace('/', '-')}.pdf"


def render(order: PurchaseOrder) -> bytes:
    with scope(business=order.business), translation.override(order.language):
        html = render_to_string("purchasing/po_pdf.html", context(order))
    return HTML(string=html, url_fetcher=LocalFiles(font_files())).write_pdf()
