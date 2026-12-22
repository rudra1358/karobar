"""The units every business starts with (brief Section 7).

Each business gets its own Unit rows, so an owner can archive the ones they never use
and add their own ("tin", "carton"). These seeded ones keep a `system_key`, and their
name and symbol come from here, translated into the reader's language: "10 pcs" in
English, "10 નંગ" in Gujarati. A custom unit shows exactly what the owner typed.

`allows_decimal`: can a quantity have a fractional part? 2.5 kg yes, 2.5 pieces no.
A dozen can be half (6 eggs), so it allows decimals.
"""

from dataclasses import dataclass

from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy


@dataclass(frozen=True)
class SystemUnit:
    key: str
    name: Promise
    symbol: Promise  # shown after quantities: "10 pcs"
    allows_decimal: bool


SYSTEM_UNITS: tuple[SystemUnit, ...] = (
    SystemUnit("pcs", _("Pieces"), pgettext_lazy("unit symbol", "pcs"), False),
    SystemUnit("kg", _("Kilogram"), pgettext_lazy("unit symbol", "kg"), True),
    SystemUnit("g", _("Gram"), pgettext_lazy("unit symbol", "g"), True),
    SystemUnit("litre", _("Litre"), pgettext_lazy("unit symbol", "litre"), True),
    SystemUnit("ml", _("Millilitre"), pgettext_lazy("unit symbol", "ml"), True),
    SystemUnit("metre", _("Metre"), pgettext_lazy("unit symbol", "metre"), True),
    SystemUnit("box", _("Box"), pgettext_lazy("unit symbol", "box"), False),
    SystemUnit("packet", _("Packet"), pgettext_lazy("unit symbol", "packet"), False),
    SystemUnit("dozen", _("Dozen"), pgettext_lazy("unit symbol", "dozen"), True),
    SystemUnit("bag", _("Bag"), pgettext_lazy("unit symbol", "bag"), False),
    SystemUnit("bundle", _("Bundle"), pgettext_lazy("unit symbol", "bundle"), False),
    SystemUnit("roll", _("Roll"), pgettext_lazy("unit symbol", "roll"), False),
    SystemUnit("set", _("Set"), pgettext_lazy("unit symbol", "set"), False),
    SystemUnit("pair", _("Pair"), pgettext_lazy("unit symbol", "pair"), False),
    SystemUnit("quintal", _("Quintal"), pgettext_lazy("unit symbol", "quintal"), True),
    SystemUnit("ton", _("Tonne"), pgettext_lazy("unit symbol", "ton"), True),
)

BY_KEY: dict[str, SystemUnit] = {unit.key: unit for unit in SYSTEM_UNITS}
CHOICES = [(unit.key, unit.name) for unit in SYSTEM_UNITS]
