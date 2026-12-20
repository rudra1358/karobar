"""Operator forms. Plain English is fine here: only Rudra uses these pages, but strings
are still translatable so the code looks like every other page."""

from django import forms
from django.utils.translation import gettext_lazy as _
from phonenumber_field.formfields import PhoneNumberField

from apps.accounts.models import Language
from apps.gst.states import state_choices


class NewBusinessForm(forms.Form):
    name = forms.CharField(
        label=_("Business name"),
        max_length=120,
        widget=forms.TextInput(attrs={"class": "input"}),
        error_messages={"required": _("Enter the business name")},
    )
    city = forms.CharField(
        label=_("City or town"),
        max_length=80,
        required=False,
        widget=forms.TextInput(attrs={"class": "input"}),
    )
    state = forms.ChoiceField(
        label=_("State"),
        required=False,
        widget=forms.Select(attrs={"class": "select"}),
    )
    default_language = forms.ChoiceField(
        label=_("Language of the business"),
        choices=Language.choices,
        initial=Language.GUJARATI,
        widget=forms.Select(attrs={"class": "select"}),
    )
    owner_name = forms.CharField(
        label=_("Owner's name"),
        max_length=150,
        widget=forms.TextInput(attrs={"class": "input"}),
        error_messages={"required": _("Enter the owner's name")},
    )
    owner_phone = PhoneNumberField(
        label=_("Owner's mobile number"),
        region="IN",
        widget=forms.TextInput(attrs={"class": "input", "inputmode": "tel"}),
        error_messages={
            "required": _("Enter the owner's mobile number"),
            "invalid": _("Enter a 10-digit mobile number, like 98765 43210"),
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["state"].choices = [("", _("Choose a state")), *state_choices()]


class MemberLimitForm(forms.Form):
    max_members = forms.IntegerField(
        label=_("Most people in this business"),
        min_value=1,
        max_value=500,
        widget=forms.TextInput(attrs={"class": "input input--short num", "inputmode": "numeric"}),
        error_messages={
            "required": _("Enter a number"),
            "invalid": _("Enter a whole number, like 10"),
            "min_value": _("Enter 1 or more"),
            "max_value": _("Enter 500 or less"),
        },
    )
