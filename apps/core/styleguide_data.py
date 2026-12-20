"""Sample content for /styleguide/ only: a small hardware shop's stock.

Realistic, so layouts are tested with real lengths and mixed scripts, but fictional:
no real business, person or GSTIN. Never import this outside the styleguide.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class SampleItem:
    name: str
    lang: str  # the script the owner typed the name in: en, gu or hi
    code: str
    category: str
    quantity: Decimal
    unit: str
    rate: Decimal
    reorder_level: Decimal

    @property
    def value(self) -> Decimal:
        return (self.quantity * self.rate).quantize(Decimal("0.01"))

    @property
    def status(self) -> str:
        if self.quantity <= 0:
            return "out"
        if self.quantity <= self.reorder_level:
            return "low"
        return "ok"


ITEMS = (
    SampleItem(
        "Ambuja Cement 50 kg",
        "en",
        "CEM-050",
        "Cement",
        Decimal("120"),
        "bag",
        Decimal("395.00"),
        Decimal("40"),
    ),
    SampleItem(
        "PVC પાઇપ 1 ઇંચ (3 મીટર)",
        "gu",
        "PVC-100",
        "Pipes",
        Decimal("18"),
        "pcs",
        Decimal("145.50"),
        Decimal("25"),
    ),
    SampleItem(
        "Tata Tiscon TMT 12 mm",
        "en",
        "TMT-012",
        "Steel",
        Decimal("2.450"),
        "tonne",
        Decimal("62500.00"),
        Decimal("1"),
    ),
    SampleItem(
        "Asian Paints Apex 20 L",
        "en",
        "PNT-APX20",
        "Paint",
        Decimal("0"),
        "bucket",
        Decimal("4280.00"),
        Decimal("3"),
    ),
    SampleItem(
        "हैवेल्स तार 1.5 sq mm (90 मीटर)",
        "hi",
        "WIR-150",
        "Wire",
        Decimal("6"),
        "coil",
        Decimal("1890.00"),
        Decimal("8"),
    ),
)

STATUS_LABELS = {
    "ok": (_("In stock"), "circle-check", "ok"),
    "low": (_("Low stock"), "triangle-alert", "warn"),
    "out": (_("Out of stock"), "circle-x", "danger"),
}

# Colour tokens with their contrast, from docs/DESIGN.md.
SWATCHES = (
    # (css class suffix, token, value, note)
    ("ink", "--ink", "#0F1B27", "15.65:1 on page"),
    ("ink-2", "--ink-2", "#3C4855", "9.33:1 on surface"),
    ("muted", "--muted", "#56626E", "6.24:1 on surface"),
    ("border", "--border", "#C3CBD3", "1.64:1, decorative only"),
    ("primary", "--primary", "#1D4E89", "white on it 8.39:1"),
    ("focus", "--focus", "#FFBF47", "focus ring"),
    ("ok", "--ok / --ok-bg", "#1E6B34", "5.63:1"),
    ("warn", "--warn / --warn-bg", "#6E4A00", "7.06:1"),
    ("danger", "--danger / --danger-bg", "#B0261C", "5.72:1"),
    ("page", "--page", "#F1F3F5", "page background"),
    ("surface", "--surface", "#FFFFFF", "panels, inputs"),
)

TYPE_SCALE = (
    ("--fs-xl", "32px", "page title (desktop)"),
    ("--fs-l", "26px", "page title (mobile), big counts"),
    ("--fs-m", "20px", "section headings"),
    ("--fs-base", "17px", "body, inputs, buttons"),
    ("--fs-s", "15px", "hints, meta"),
)

NUMBER_EXAMPLES = (
    Decimal("0"),
    Decimal("950"),
    Decimal("12500.5"),
    Decimal("125000"),
    Decimal("4567890.25"),
    Decimal("-1500"),
)

INVALID_DEMO_DATA = {"supplier": "", "quantity": "twelve", "rate": "395", "notes": ""}


def context() -> dict:
    items = []
    for item in ITEMS:
        label, icon, tone = STATUS_LABELS[item.status]
        items.append({"item": item, "status_label": label, "status_icon": icon, "tone": tone})
    return {
        "items": items,
        "total_value": sum((item.value for item in ITEMS), Decimal("0")),
        "swatches": SWATCHES,
        "type_scale": TYPE_SCALE,
        "number_examples": NUMBER_EXAMPLES,
    }
