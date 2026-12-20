"""Forms for business pages."""

from django import forms
from django.utils.translation import gettext_lazy as _
from django_scopes import scope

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
