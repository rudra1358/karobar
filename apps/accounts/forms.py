"""Sign-in, two-step code, forgotten and new password forms.

Django's AuthenticationForm does the important work: in clean() it calls
`authenticate(request, username=..., password=...)` (our backends), and refuses
inactive accounts. We only change the labels, the messages and the widgets, and add
"Remember this device".
"""

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm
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


class ForgotPasswordForm(PasswordResetForm):
    """ "Forgot your password?" for people with an email (owners, usually)."""

    email = forms.EmailField(
        label=_("Your email"),
        max_length=254,
        error_messages={
            "required": _("Enter your email"),
            "invalid": _("Enter an email address, like name@example.com"),
        },
        widget=forms.EmailInput(attrs={"class": "input", "autocomplete": "email"}),
    )


class NewPasswordForm(forms.Form):
    """Choose a new password, from an emailed link or a sign-in link from the owner.

    One box with a "Show" button instead of typing it twice: people can check what they
    typed, which is easier on a phone (the same as the invite page).
    """

    new_password = forms.CharField(
        label=_("New password"),
        help_text=_("At least 8 characters. Not just numbers, and not easy to guess."),
        strip=False,
        error_messages={"required": _("Choose a password")},
        widget=forms.PasswordInput(attrs={"class": "input", "autocomplete": "new-password"}),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_new_password(self):
        password = self.cleaned_data["new_password"]
        password_validation.validate_password(password, user=self.user)
        return password

    def save(self, commit=True):
        self.user.set_password(self.cleaned_data["new_password"])
        if commit:
            self.user.save(update_fields=["password"])
        return self.user
