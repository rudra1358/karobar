"""Forms for business pages."""

from django import forms
from django.contrib.auth import password_validation
from django.db.models import Case, Value, When
from django.utils.translation import gettext_lazy as _
from django_scopes import scope
from phonenumber_field.formfields import PhoneNumberField

from apps.accounts.models import Language, User
from apps.core.forms import money_field
from apps.gst.states import state_choices

from . import permissions
from .models import Business, Membership, Role

AREAS = [
    ("", _("Everything")),
    ("member", _("Team")),
    ("invite", _("Invites")),
    ("role", _("Roles")),
    ("business", _("Business details")),
    ("item", _("Items, units and categories")),
    ("stock", _("Stock")),
    ("location", _("Locations")),
    ("supplier", _("Suppliers")),
    ("order", _("Purchase orders")),
    ("receipt", _("Goods received")),
    ("payment", _("Payments")),
]

# Areas whose actions don't all start with "<area>.": items include units, categories and
# item imports; stock includes opening stock imports.
AREA_PREFIXES = {
    "item": ("item.", "unit.", "category.", "import.items"),
    "stock": ("stock.", "import.opening_stock"),
    "supplier": ("supplier.", "import.suppliers"),
}


class ActivityFilterForm(forms.Form):
    """The filters above the Activity log. Every field is optional."""

    person = forms.ChoiceField(
        label=_("Person"), required=False, widget=forms.Select(attrs={"class": "select"})
    )
    area = forms.ChoiceField(
        label=_("What changed"),
        choices=AREAS,
        required=False,
        widget=forms.Select(attrs={"class": "select"}),
    )
    since = forms.DateField(
        label=_("From"),
        required=False,
        widget=forms.DateInput(attrs={"class": "input input--short", "type": "date"}),
        error_messages={"invalid": _("Enter a date, like 31/03/2026")},
    )
    until = forms.DateField(
        label=_("To"),
        required=False,
        widget=forms.DateInput(attrs={"class": "input input--short", "type": "date"}),
        error_messages={"invalid": _("Enter a date, like 31/03/2026")},
    )

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)
        with scope(business=business):
            members = (
                Membership.objects.for_business(business)
                .select_related("user")
                .order_by("user__full_name")
            )
            people = [(str(m.user.public_id), m.user.full_name) for m in members]
        self.fields["person"].choices = [("", _("Everyone")), *people]
        for field in self.fields.values():
            field.hide_optional = True  # every filter is optional: no "(optional)" on each

    def clean(self):
        cleaned = super().clean()
        since, until = cleaned.get("since"), cleaned.get("until")
        if since and until and since > until:
            self.add_error("until", _("The end date must be on or after the start date"))
        return cleaned


class JoinForm(forms.Form):
    """A new person accepting an invite: their name, a password and their language."""

    full_name = forms.CharField(
        label=_("Your full name"),
        max_length=150,
        error_messages={"required": _("Enter your name")},
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "name"}),
    )
    password = forms.CharField(
        label=_("Choose a password"),
        help_text=_("At least 8 characters. Not just numbers, and not easy to guess."),
        strip=False,
        error_messages={"required": _("Choose a password")},
        widget=forms.PasswordInput(attrs={"class": "input", "autocomplete": "new-password"}),
    )
    language = forms.ChoiceField(
        label=_("Language"),
        choices=Language.choices,
        widget=forms.RadioSelect(attrs={"class": "radio"}),
    )

    def __init__(self, *args, phone, **kwargs):
        super().__init__(*args, **kwargs)
        self._phone = phone

    def clean_password(self):
        password = self.cleaned_data["password"]
        candidate = User(phone=self._phone, full_name=self.data.get("full_name", ""))
        password_validation.validate_password(password, user=candidate)
        return password


# --- Business details, setup wizard, invites -----------------------------------------------

_YES_NO = [("True", _("Yes")), ("False", _("No"))]


class BusinessDetailsForm(forms.ModelForm):
    """Business details: the setup wizard's first step and, later, the Settings page.

    A ModelForm builds its fields from the model. When it's checked, it also runs the
    model's own checks (Business.clean(): the GSTIN's format, checksum and state), so
    those errors appear next to the right box. The view still saves through
    services.update_business(), never form.save().
    """

    gst_registered = forms.TypedChoiceField(
        label=_("Are you GST registered?"),
        choices=_YES_NO,
        coerce=lambda value: value == "True",
        widget=forms.RadioSelect(attrs={"class": "radio"}),
        error_messages={"required": _("Choose Yes or No")},
    )

    class Meta:
        model = Business
        fields = (
            "name",
            "gst_registered",
            "gstin",
            "legal_name",
            "state",
            "city",
            "address",
            "pin_code",
            "phone",
            "email",
        )
        labels = {
            "name": _("Business name"),
            "gstin": _("GSTIN"),
            "legal_name": _("Legal name"),
            "state": _("State"),
            "city": _("City or town"),
            "address": _("Address"),
            "pin_code": _("PIN code"),
            "phone": _("Business phone"),
            "email": _("Business email"),
        }
        help_texts = {
            "name": _("The name your customers and suppliers know."),
            "gstin": _(
                "15 letters and numbers, starting with your state code. "
                "It's on your GST certificate."
            ),
            "legal_name": _("As on the GST certificate, if it's different."),
            "state": _("Where the business is registered. It decides which GST applies."),
        }
        error_messages = {
            "name": {"required": _("Enter the business name")},
            "email": {"invalid": _("Enter an email address, like name@example.com")},
            "phone": {"invalid": _("Enter a phone number, like 98765 43210")},
        }
        widgets = {
            "name": forms.TextInput(attrs={"class": "input", "autocomplete": "organization"}),
            "gstin": forms.TextInput(
                attrs={
                    "class": "input",
                    "autocapitalize": "characters",
                    "spellcheck": "false",
                    "translate": "no",
                }
            ),
            "legal_name": forms.TextInput(attrs={"class": "input"}),
            "state": forms.Select(attrs={"class": "select"}),
            "city": forms.TextInput(attrs={"class": "input", "autocomplete": "address-level2"}),
            "address": forms.Textarea(
                attrs={"class": "textarea", "rows": 3, "autocomplete": "street-address"}
            ),
            "pin_code": forms.TextInput(
                attrs={
                    "class": "input input--short num",
                    "inputmode": "numeric",
                    "autocomplete": "postal-code",
                }
            ),
            "phone": forms.TextInput(
                attrs={"class": "input", "inputmode": "tel", "autocomplete": "tel"}
            ),
            "email": forms.EmailInput(attrs={"class": "input", "autocomplete": "email"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["state"].choices = [("", _("Choose a state")), *state_choices()]
        self.fields["gst_registered"].initial = str(self.instance.gst_registered)
        self.fields["gstin"].required = False  # needed only for "Yes"; the model checks
        self.fields["gstin"].hide_optional = True

    def clean_gstin(self):
        return self.cleaned_data["gstin"].strip().upper().replace(" ", "")


class LanguageForm(forms.Form):
    default_language = forms.ChoiceField(
        label=_("Language for messages and documents"),
        help_text=_(
            "Used for invite messages and, later, purchase orders you send. Everyone "
            "still chooses their own language for the app."
        ),
        choices=Language.choices,
        widget=forms.RadioSelect(attrs={"class": "radio"}),
    )


class RoleChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, role):
        description = permissions.SystemRole.DESCRIPTIONS.get(role.system_key)
        return f"{role.label}: {description}" if description else role.label


class InviteForm(forms.Form):
    """Invite one person: their name, mobile number and role."""

    name = forms.CharField(
        label=_("Their name"),
        max_length=150,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
        error_messages={"required": _("Enter their name")},
    )
    phone = PhoneNumberField(
        label=_("Their mobile number"),
        help_text=_("They will sign in with this number."),
        region="IN",
        widget=forms.TextInput(attrs={"class": "input", "inputmode": "tel", "autocomplete": "off"}),
        error_messages={
            "required": _("Enter their mobile number"),
            "invalid": _("Enter a 10-digit mobile number, like 98765 43210"),
        },
    )
    role = RoleChoiceField(
        label=_("Role"),
        queryset=Role.objects.none(),
        empty_label=None,
        widget=forms.RadioSelect(attrs={"class": "radio"}),
        error_messages={"required": _("Choose a role")},
    )

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].queryset = roles_for_choosing(business)
        self.fields["role"].to_field_name = "public_id"
        staff = next((r for r in self.fields["role"].queryset if r.system_key == "staff"), None)
        if staff and not self.is_bound:
            self.initial.setdefault("role", staff.public_id)


def roles_for_choosing(business):
    """The business's roles that can be given to someone: system roles first, in a fixed
    order (Owner, Manager, Staff, Accountant), then custom roles by name."""
    order = Case(
        *[
            When(system_key=key, then=Value(i))
            for i, key in enumerate(permissions.SystemRole.LABELS)
        ],
        default=Value(99),
    )
    return (
        Role.objects.for_business(business)
        .filter(is_archived=False)
        .annotate(order=order)
        .order_by("order", "name")
    )


class RoleForm(forms.Form):
    """Change one person's role."""

    role = RoleChoiceField(
        label=_("Role"),
        queryset=Role.objects.none(),
        empty_label=None,
        widget=forms.RadioSelect(attrs={"class": "radio"}),
        error_messages={"required": _("Choose a role")},
    )

    def __init__(self, *args, business, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].queryset = roles_for_choosing(business)
        self.fields["role"].to_field_name = "public_id"


class RoleEditForm(forms.Form):
    """A custom role: its name, and what it allows, as checkboxes grouped by module."""

    name = forms.CharField(
        label=_("Role name"),
        max_length=60,
        help_text=_("For example: Godown in-charge, Counter staff."),
        error_messages={"required": _("Enter a name for the role")},
        widget=forms.TextInput(attrs={"class": "input"}),
    )
    permissions = forms.MultipleChoiceField(
        label=_("What this role can do"),
        required=False,
        choices=[
            (p.code, p.label) for p in permissions.CATALOGUE if p.code in permissions.ASSIGNABLE
        ],
        widget=forms.CheckboxSelectMultiple(),
    )

    def groups(self):
        """[(module label, [checkbox, ...]), ...] in catalogue order, for the template."""
        by_code = {box.data["value"]: box for box in self["permissions"]}
        result = []
        for module in permissions.MODULES:
            boxes = [
                by_code[p.code]
                for p in permissions.CATALOGUE
                if p.module == module.key and p.code in by_code
            ]
            if boxes:
                result.append((module.label, boxes))
        return result


class BusinessSettingsForm(BusinessDetailsForm):
    """The Settings page: the business details plus its language."""

    class Meta(BusinessDetailsForm.Meta):
        fields = (*BusinessDetailsForm.Meta.fields, "default_language")
        labels = {
            **BusinessDetailsForm.Meta.labels,
            "default_language": _("Language for messages and documents"),
        }
        help_texts = {
            **BusinessDetailsForm.Meta.help_texts,
            "default_language": _(
                "Used for invite messages and, later, purchase orders you send. Everyone "
                "still chooses their own language for the app."
            ),
        }
        widgets = {
            **BusinessDetailsForm.Meta.widgets,
            "default_language": forms.RadioSelect(attrs={"class": "radio"}),
        }


class PurchaseSettingsForm(forms.ModelForm):
    """The "Purchase orders" part of the Settings page (brief 8.9)."""

    po_approval_limit = money_field(
        _("Orders that need approval (₹)"),
        help_text=_(
            "Orders with a total at or above this wait for the owner, or someone allowed "
            "to approve. Leave empty if no order needs approval."
        ),
    )

    class Meta:
        model = Business
        fields = (
            "po_prefix",
            "grn_prefix",
            "po_approval_limit",
            "allow_over_receiving",
            "round_off_totals",
            "po_terms",
        )
        labels = {
            "po_prefix": _("Start of purchase order numbers"),
            "grn_prefix": _("Start of goods receipt numbers"),
            "allow_over_receiving": _("Allow receiving more than ordered"),
            "round_off_totals": _("Round order totals to the nearest rupee"),
            "po_terms": _("Terms printed on every purchase order"),
        }
        help_texts = {
            "po_prefix": _("PO gives numbers like PO/2026-27/0001."),
            "grn_prefix": _("GRN gives numbers like GRN/2026-27/0001."),
            "allow_over_receiving": _(
                "When it's off, nobody can receive more than is still due on an order. "
                "When it's on, they must give a reason."
            ),
            "round_off_totals": _("Adds a Round off line, like Indian invoices."),
            "po_terms": _("For example: delivery within 7 days, payment in 30 days."),
        }
        error_messages = {
            "po_prefix": {"required": _("Enter the start of the number, like PO")},
            "grn_prefix": {"required": _("Enter the start of the number, like GRN")},
        }
        widgets = {
            "po_prefix": forms.TextInput(attrs={"class": "input input--short"}),
            "grn_prefix": forms.TextInput(attrs={"class": "input input--short"}),
            "po_terms": forms.Textarea(attrs={"class": "textarea", "rows": 3}),
        }

    def clean_po_prefix(self):
        return self.cleaned_data["po_prefix"].strip().upper()

    def clean_grn_prefix(self):
        return self.cleaned_data["grn_prefix"].strip().upper()
