"""Forms for suppliers. Views save through apps/suppliers/services.py, never form.save()."""

from decimal import Decimal

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.businesses.idempotency import OnceForm
from apps.core.forms import NumberField, number_errors, number_input
from apps.gst.states import state_choices

from .models import Registration, Supplier

TEXT = {"class": "input"}


class SupplierForm(forms.ModelForm):
    opening_balance = NumberField(
        label=_("Amount you owed them when you started (₹)"),
        required=False,
        max_digits=14,
        decimal_places=2,
        widget=number_input("input--short"),
        help_text=_(
            "From your old books, if anything was unpaid. Put a minus sign if they owed you, "
            "like -500."
        ),
        error_messages=number_errors(2),
    )
    payment_days = forms.IntegerField(
        label=_("Payment terms (days)"),
        required=False,
        min_value=0,
        max_value=365,
        widget=forms.TextInput(attrs={"class": "input input--short num", "inputmode": "numeric"}),
        help_text=_("How many days after delivery you usually pay. Like 30."),
        error_messages={
            "invalid": _("Enter a whole number of days, like 30"),
            "min_value": _("Enter 0 or more"),
            "max_value": _("Enter at most 365 days"),
        },
    )

    class Meta:
        model = Supplier
        fields = (
            "name",
            "contact_person",
            "phone",
            "whatsapp",
            "email",
            "registration",
            "gstin",
            "pan",
            "state",
            "city",
            "address",
            "pin_code",
            "payment_days",
            "opening_balance",
            "notes",
        )
        labels = {
            "name": _("Supplier name"),
            "contact_person": _("Contact person"),
            "phone": _("Phone"),
            "whatsapp": _("WhatsApp number"),
            "email": _("Email"),
            "registration": _("GST"),
            "gstin": _("GSTIN"),
            "pan": _("PAN"),
            "state": _("State"),
            "city": _("City or town"),
            "address": _("Address"),
            "pin_code": _("PIN code"),
            "notes": _("Notes"),
        }
        help_texts = {
            "name": _("As it's on their bills."),
            "gstin": _("15 letters and numbers, on their bills. We fill in the state from it."),
            "pan": _("Filled in from the GSTIN if you leave it empty."),
            "state": _("Where they send goods from. It decides which GST applies."),
        }
        error_messages = {
            "name": {"required": _("Enter the supplier's name")},
            "email": {"invalid": _("Enter an email address, like name@example.com")},
            "phone": {"invalid": _("Enter a phone number, like 98765 43210")},
            "whatsapp": {"invalid": _("Enter a phone number, like 98765 43210")},
        }
        widgets = {
            "name": forms.TextInput(attrs={**TEXT, "autocomplete": "off"}),
            "contact_person": forms.TextInput(attrs={**TEXT, "autocomplete": "off"}),
            "phone": forms.TextInput(attrs={**TEXT, "inputmode": "tel", "autocomplete": "off"}),
            "whatsapp": forms.TextInput(attrs={**TEXT, "inputmode": "tel", "autocomplete": "off"}),
            "email": forms.EmailInput(attrs={**TEXT, "autocomplete": "off"}),
            "registration": forms.RadioSelect(attrs={"class": "radio"}),
            "gstin": forms.TextInput(
                attrs={
                    **TEXT,
                    "autocapitalize": "characters",
                    "spellcheck": "false",
                    "translate": "no",
                }
            ),
            "pan": forms.TextInput(
                attrs={
                    "class": "input input--short",
                    "autocapitalize": "characters",
                    "spellcheck": "false",
                    "translate": "no",
                }
            ),
            "state": forms.Select(attrs={"class": "select"}),
            "city": forms.TextInput(attrs=TEXT),
            "address": forms.Textarea(attrs={"class": "textarea", "rows": 3}),
            "pin_code": forms.TextInput(
                attrs={"class": "input input--short num", "inputmode": "numeric"}
            ),
            "notes": forms.Textarea(attrs={"class": "textarea", "rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["state"].choices = [("", _("Choose a state")), *state_choices()]
        self.fields["registration"].choices = Registration.choices
        self.fields["gstin"].required = False  # needed only when registered; the service checks
        self.fields["gstin"].hide_optional = True

    def clean_gstin(self):
        return self.cleaned_data["gstin"].strip().upper().replace(" ", "").replace("-", "")

    def clean(self):
        data = super().clean()
        # Checked here too (the service checks it again), so it shows with the other
        # mistakes in one go instead of after they are fixed.
        if data.get("registration") not in (None, Registration.UNREGISTERED) and not data.get(
            "gstin"
        ):
            self.add_error("gstin", _("Enter the GSTIN, or choose Not GST registered"))
        return data

    def clean_opening_balance(self):
        return self.cleaned_data["opening_balance"] or Decimal(0)

    def _post_clean(self):
        # The service runs the model's checks (after tidying and filling in the state),
        # so skip ModelForm's own instance checks here.
        pass


class NewSupplierForm(OnceForm, SupplierForm):
    """Adding a supplier: a double tap adds it once (D-011)."""


class SupplierFilterForm(forms.Form):
    SHOW_CHOICES = [("", _("Suppliers in use")), ("archived", _("Archived suppliers"))]

    q = forms.CharField(
        label=_("Search"),
        required=False,
        max_length=100,
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "type": "search",
                "autocomplete": "off",
                "enterkeyhint": "search",
            }
        ),
        help_text=_("Name, contact, city, phone or GSTIN"),
    )
    show = forms.ChoiceField(
        label=_("Show"),
        choices=SHOW_CHOICES,
        required=False,
        widget=forms.Select(attrs={"class": "select"}),
    )

    def values(self) -> tuple[str, bool]:
        if not self.is_valid():
            return "", False
        return self.cleaned_data["q"].strip(), self.cleaned_data["show"] == "archived"
