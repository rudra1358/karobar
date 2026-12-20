"""Indian states and union territories with their GST state codes.

The code is the first two digits of every GSTIN, and it decides the tax type on a
purchase order (Phase 4): same state as the delivery location means CGST + SGST
(or CGST + UTGST in a union territory without its own legislature); a different
state means IGST (D-018).

Codes are fixed by the GST Network; they are not alphabetical. Sources and the
check date: docs/research/RESEARCH_NOTES.md, Part C section 5.3. Code 28 (Andhra
Pradesh before 2014) is left out on purpose: GST began in 2017, so no GSTIN uses it.
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class State:
    code: str  # two digits, e.g. "24"
    name: str  # translated when displayed (gettext_lazy)
    union_territory: bool = False
    # Union territories without a legislature charge UTGST instead of SGST.
    utgst: bool = False
    # Still valid inside old GSTINs, but not offered in forms.
    legacy: bool = False


STATES: tuple[State, ...] = (
    State("01", _("Jammu and Kashmir"), union_territory=True),
    State("02", _("Himachal Pradesh")),
    State("03", _("Punjab")),
    State("04", _("Chandigarh"), union_territory=True, utgst=True),
    State("05", _("Uttarakhand")),
    State("06", _("Haryana")),
    State("07", _("Delhi"), union_territory=True),
    State("08", _("Rajasthan")),
    State("09", _("Uttar Pradesh")),
    State("10", _("Bihar")),
    State("11", _("Sikkim")),
    State("12", _("Arunachal Pradesh")),
    State("13", _("Nagaland")),
    State("14", _("Manipur")),
    State("15", _("Mizoram")),
    State("16", _("Tripura")),
    State("17", _("Meghalaya")),
    State("18", _("Assam")),
    State("19", _("West Bengal")),
    State("20", _("Jharkhand")),
    State("21", _("Odisha")),
    State("22", _("Chhattisgarh")),
    State("23", _("Madhya Pradesh")),
    State("24", _("Gujarat")),
    # Daman and Diu merged into 26 in January 2020; older GSTINs may still start with 25.
    State("25", _("Daman and Diu"), union_territory=True, utgst=True, legacy=True),
    State("26", _("Dadra and Nagar Haveli and Daman and Diu"), union_territory=True, utgst=True),
    State("27", _("Maharashtra")),
    State("29", _("Karnataka")),
    State("30", _("Goa")),
    State("31", _("Lakshadweep"), union_territory=True, utgst=True),
    State("32", _("Kerala")),
    State("33", _("Tamil Nadu")),
    State("34", _("Puducherry"), union_territory=True),
    State("35", _("Andaman and Nicobar Islands"), union_territory=True, utgst=True),
    State("36", _("Telangana")),
    State("37", _("Andhra Pradesh")),
    State("38", _("Ladakh"), union_territory=True, utgst=True),
    # Areas outside territorial waters. Its tax type is undecided until Phase 4 (D-018).
    State("97", _("Other Territory")),
)

BY_CODE: dict[str, State] = {state.code: state for state in STATES}


def get_state(code: str) -> State | None:
    return BY_CODE.get(code)


def state_choices() -> list[tuple[str, str]]:
    """For a form's <select>: current states only, sorted by name in the active language."""
    current = [state for state in STATES if not state.legacy]
    return sorted(((s.code, str(s.name)) for s in current), key=lambda choice: choice[1])
