"""Links that let someone set a new password: emailed to owners ("Forgot your password?"),
or made by an owner on the Team page and sent to a staff member on WhatsApp.

Django's PasswordResetTokenGenerator does the work. A token is a timestamp plus an HMAC
(a signature made with SECRET_KEY) of the user's id, password hash, last sign-in time
and the timestamp. Nothing is stored. The token stops working when:
  - PASSWORD_RESET_TIMEOUT has passed (72 hours, settings/base.py);
  - the password changes (so the link works once: using it changes the password);
  - the person signs in (last sign-in time changes);
  - "Log out other devices" is used: we add session_version to the signed values.
"""

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


class NewPasswordTokens(PasswordResetTokenGenerator):
    key_salt = "apps.accounts.tokens.NewPasswordTokens"

    def _make_hash_value(self, user, timestamp):
        return f"{super()._make_hash_value(user, timestamp)}:{user.session_version}"


new_password_tokens = NewPasswordTokens()


def link_parts(user) -> dict[str, str]:
    """The URL arguments for accounts:new_password."""
    return {
        "uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": new_password_tokens.make_token(user),
    }
