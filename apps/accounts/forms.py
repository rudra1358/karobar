"""Sign-in form.

Django's AuthenticationForm does the important work: in clean() it calls
`authenticate(request, username=..., password=...)` (our backends), and refuses
inactive accounts. We only change the labels, the messages and the widgets, and add
"Remember this device".
"""

from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.utils.translation import gettext_lazy as _


class SignInForm(AuthenticationForm):
    error_messages = {
        # Deliberately doesn't say which part was wrong: that would tell a stranger
        # whether a number has an account.
        "invalid_login": _(
            "The mobile number or email, or the password, is not right. Check both and try again."
        ),
        "inactive": _("This account is turned off. Ask your business owner to turn it on."),
    }

    remember = forms.BooleanField(
        label=_("Remember this device for 30 days"),
        required=False,
        widget=forms.CheckboxInput(),
    )

    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        username = self.fields["username"]
        username.label = _("Mobile number or email")
        username.max_length = 254
        username.error_messages["required"] = _("Enter your mobile number or email")
        username.widget = forms.TextInput(
            attrs={
                "class": "input",
                "autocomplete": "username",
                "autocapitalize": "none",
                "spellcheck": "false",
                "autofocus": True,
                "maxlength": 254,
            }
        )
        password = self.fields["password"]
        password.label = _("Password")
        password.error_messages["required"] = _("Enter your password")
        password.widget = forms.PasswordInput(
            attrs={"class": "input", "autocomplete": "current-password"}
        )


class CodeForm(forms.Form):
    """One code: 6 digits from the authenticator app, or a recovery code."""

    code = forms.CharField(
        label=_("Code"),
        max_length=20,
        error_messages={"required": _("Enter the code")},
        widget=forms.TextInput(
            attrs={
                "class": "input input--short",
                "autocomplete": "one-time-code",
                "autocapitalize": "none",
                "spellcheck": "false",
                "autofocus": True,
            }
        ),
    )

    def __init__(self, *args, check=None, wrong_message="", **kwargs):
        super().__init__(*args, **kwargs)
        self._check = check
        self._wrong = wrong_message

    def clean_code(self):
        code = self.cleaned_data["code"]
        if self._check is not None and not self._check(code):
            raise forms.ValidationError(self._wrong)
        return code
