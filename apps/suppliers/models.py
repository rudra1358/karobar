"""Suppliers: who the business buys from (brief 7 and 8.4).

What a supplier is owed is worked out in apps/purchasing/payments.py: the opening balance,
plus the bills of goods received, minus payments. Only the opening balance is stored here,
for what was owed on the day the business started using the app.
"""

import re

from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _
from phonenumber_field.modelfields import PhoneNumberField

from apps.businesses.models import PIN_CODE
from apps.businesses.tenancy import TenantModel
from apps.core.search import normalize
from apps.gst.states import state_choices

PAN = RegexValidator(
    re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$"),
    _("A PAN has 10 characters: 5 letters, 4 digits, then a letter, like ABCDE1234F."),
)


class Registration(models.TextChoices):
    """Whether the supplier charges GST (apps/gst/tax.py)."""

    REGISTERED = "registered", _("GST registered")
    COMPOSITION = "composition", _("Composition scheme (charges no GST)")
    UNREGISTERED = "unregistered", _("Not GST registered")


class Supplier(TenantModel):
    name = models.CharField(_("supplier name"), max_length=120)
    contact_person = models.CharField(_("contact person"), max_length=80, blank=True)
    phone = PhoneNumberField(_("phone"), blank=True)
    whatsapp = PhoneNumberField(
        _("WhatsApp number"), blank=True, help_text=_("Leave empty if it's the same as the phone.")
    )
    email = models.EmailField(_("email"), blank=True)
    address = models.TextField(_("address"), blank=True)
    city = models.CharField(_("city or town"), max_length=80, blank=True)
    state = models.CharField(_("state"), max_length=2, choices=state_choices, blank=True)
    pin_code = models.CharField(_("PIN code"), max_length=6, blank=True, validators=[PIN_CODE])
    registration = models.CharField(
        _("GST registration"),
        max_length=12,
        choices=Registration.choices,
        default=Registration.UNREGISTERED,
    )
    gstin = models.CharField(_("GSTIN"), max_length=15, blank=True)
    pan = models.CharField(_("PAN"), max_length=10, blank=True, validators=[PAN])
    payment_days = models.PositiveSmallIntegerField(
        _("payment terms (days)"), null=True, blank=True
    )
    # What the business owed this supplier when it started using the app. Negative:
    # the supplier owed the business (an advance paid earlier).
    opening_balance = models.DecimalField(
        _("amount owed at the start"), max_digits=14, decimal_places=2, default=0
    )
    notes = models.TextField(_("notes"), blank=True)
    is_archived = models.BooleanField(default=False, editable=False)
    # Name, contact, city, phone digits and GSTIN, normalised for search (D-014).
    search_text = models.TextField(editable=False, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                "business",
                Lower("name"),
                name="supplier_name_unique",
                violation_error_message=_("A supplier with this name already exists."),
            ),
            models.CheckConstraint(
                condition=Q(registration="unregistered") | ~Q(gstin=""),
                name="supplier_gstin_when_registered",
                violation_error_message=_("Enter the GSTIN, or choose Not GST registered"),
            ),
        ]
        indexes = [
            models.Index(fields=["business", "is_archived", "name"], name="supplier_business_list"),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def charges_gst(self) -> bool:
        return self.registration == Registration.REGISTERED

    @property
    def whatsapp_number(self):
        return self.whatsapp or self.phone or None

    @property
    def gstin_state(self) -> str:
        return self.gstin[:2] if self.gstin else ""

    @property
    def state_mismatch(self) -> bool:
        """The GSTIN's state code isn't the chosen state (a warning, not an error)."""
        return bool(self.gstin and self.state and self.gstin_state != self.state)

    def save(self, *args, **kwargs):
        digits = self.phone.national_number if self.phone else ""
        self.search_text = normalize(
            self.name, self.contact_person, self.city, str(digits), self.gstin
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = {*update_fields, "search_text"}
        super().save(*args, **kwargs)
