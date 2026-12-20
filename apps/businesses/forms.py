"""Forms for business pages."""

from django import forms
from django.contrib.auth import password_validation
from django.utils.translation import gettext_lazy as _
from django_scopes import scope

from apps.accounts.models import Language, User

from .models import Membership

AREAS = [
    ("", _("Everything")),
    ("member", _("Team")),
    ("invite", _("Invites")),
    ("role", _("Roles")),
    ("business", _("Business details")),
]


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
