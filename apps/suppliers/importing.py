"""Importing suppliers from Excel or CSV: the "suppliers" kind of the import engine
(apps/inventory/importing.py has the reading, preview, confirm and files).

A GSTIN in the row makes the supplier "GST registered"; without one, "Not GST
registered". A composition supplier is changed on their page after the import (D-052).
The state can be written as its name in any of the three languages, or as its two-digit
code; left empty, it comes from the GSTIN.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils import translation
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from phonenumber_field.phonenumber import to_python

from apps.businesses.models import PIN_CODE
from apps.gst.gstin import validate_gstin
from apps.gst.states import STATES, get_state
from apps.inventory.importing import LANGUAGES, Column, Kind, _Checker, _key

from . import services
from .models import Registration, Supplier

COLUMNS = (
    Column(
        "name",
        gettext_lazy("Supplier name"),
        True,
        gettext_lazy("As it's on their bills."),
    ),
    Column("contact_person", gettext_lazy("Contact person")),
    Column("phone", gettext_lazy("Phone"), hint=gettext_lazy("Like 98765 43210.")),
    Column("whatsapp", gettext_lazy("WhatsApp number"), hint=gettext_lazy("If not the phone.")),
    Column("email", gettext_lazy("Email")),
    Column(
        "gstin",
        gettext_lazy("GSTIN"),
        hint=gettext_lazy("Leave empty if they aren't GST registered."),
    ),
    Column(
        "state",
        gettext_lazy("State"),
        hint=gettext_lazy("Its name, like Gujarat. Leave empty to take it from the GSTIN."),
    ),
    Column("city", gettext_lazy("City or town")),
    Column("address", gettext_lazy("Address")),
    Column("pin_code", gettext_lazy("PIN code")),
    Column(
        "payment_days",
        gettext_lazy("Payment terms (days)"),
        hint=gettext_lazy("Like 30."),
    ),
    Column(
        "opening_balance",
        gettext_lazy("Amount owed at the start"),
        hint=gettext_lazy("What you owed them when you started. Minus if they owed you."),
    ),
    Column("notes", gettext_lazy("Notes")),
)


def _state_names() -> dict[str, str]:
    """Every way to write a state: its code, and its name in each language."""
    found = {}
    for language in LANGUAGES:
        with translation.override(language):
            for state in STATES:
                found.setdefault(_key(state.name), state.code)
    for state in STATES:
        found.setdefault(state.code, state.code)
    return found


class SupplierChecker(_Checker):
    def __init__(self, business):
        super().__init__(business)
        known = Supplier.objects.for_business(business).values_list("name", "is_archived")
        self.names = {name.casefold(): archived for name, archived in known}
        self.seen: dict[str, int] = {}
        self.states = _state_names()

    def _phone(self, values, key, title):
        text = values.get(key, "")
        if not text:
            return ""
        number = to_python(text)
        if number is None or not number.is_valid():
            self.problem(title, _("enter a phone number, like 98765 43210"))
            return ""
        return number.as_e164

    def check(self, row: int, values: dict[str, str]):
        self.problems = []
        titles = {column.key: str(column.title) for column in COLUMNS}
        name = " ".join(values.get("name", "").split())
        if not name:
            self.problem(titles["name"], _("enter the supplier's name"))
        elif len(name) > 120:
            self.problem(titles["name"], _("use at most 120 characters"))
        elif name.casefold() in self.names:
            self.problem(
                titles["name"],
                _("an archived supplier has this name. Restore them instead.")
                if self.names[name.casefold()]
                else _("a supplier with this name already exists."),
            )
        else:
            first = self.seen.setdefault(name.casefold(), row)
            if first != row:
                self.problem(titles["name"], _("same name as row %(row)s.") % {"row": first})

        phone = self._phone(values, "phone", titles["phone"])
        whatsapp = self._phone(values, "whatsapp", titles["whatsapp"])
        email = values.get("email", "")
        if email:
            try:
                validate_email(email)
            except ValidationError:
                self.problem(titles["email"], _("enter an email address, like name@example.com"))

        gstin = values.get("gstin", "")
        if gstin:
            try:
                gstin = validate_gstin(gstin)
            except ValidationError as error:
                self.problem(titles["gstin"], error.messages[0])
                gstin = ""
        state = ""
        text = values.get("state", "")
        if text:
            state = self.states.get(_key(text), "")
            found = get_state(state)
            if not state or found is None or found.legacy:
                self.problem(titles["state"], _("“%(text)s” isn't a state name") % {"text": text})
                state = ""

        pin_code = values.get("pin_code", "")
        if pin_code:
            try:
                PIN_CODE(pin_code)
            except ValidationError as error:
                self.problem(titles["pin_code"], error.messages[0])

        days = None
        if values.get("payment_days"):
            try:
                days = int(values["payment_days"])
                if not 0 <= days <= 365:
                    raise ValueError
            except ValueError:
                self.problem(titles["payment_days"], _("enter a whole number of days, 0 to 365"))
        balance = self.number(values, "opening_balance", titles["opening_balance"], 2, signed=True)
        if self.problems:
            return None, self.problems
        return {
            "name": name,
            "contact_person": values.get("contact_person", "")[:80],
            "phone": phone,
            "whatsapp": whatsapp,
            "email": email,
            "gstin": gstin,
            "state": state,
            "city": values.get("city", "")[:80],
            "address": values.get("address", "")[:500],
            "pin_code": pin_code,
            "payment_days": days,
            "opening_balance": str(balance) if balance is not None else "0",
            "notes": values.get("notes", "")[:2000],
        }, []


def add(business, by, clean, _made_categories) -> None:
    services.create_supplier(
        business=business,
        by=by,
        name=clean["name"],
        contact_person=clean["contact_person"],
        phone=clean["phone"],
        whatsapp=clean["whatsapp"],
        email=clean["email"],
        registration=Registration.REGISTERED if clean["gstin"] else Registration.UNREGISTERED,
        gstin=clean["gstin"],
        state=clean["state"],
        city=clean["city"],
        address=clean["address"],
        pin_code=clean["pin_code"],
        payment_days=clean["payment_days"],
        opening_balance=Decimal(clean["opening_balance"]),
        notes=clean["notes"],
    )


def _describe(values) -> tuple[str, list[str]]:
    return values.get("name", ""), [values.get("city", ""), values.get("gstin", "")]


SUPPLIERS = Kind(
    COLUMNS,
    SupplierChecker,
    add,
    "import.suppliers",
    gettext_lazy("Suppliers"),
    lambda business: [],
    _describe,
)
