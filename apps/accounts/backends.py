"""How Django checks a sign-in.

An *authentication backend* is a class with `authenticate(request, **credentials)`:
it returns the User if the credentials are right, or None. `django.contrib.auth.
authenticate()` asks each backend in settings.AUTHENTICATION_BACKENDS in turn.

Ours come in this order:
1. `axes.backends.AxesStandaloneBackend`: refuses straight away if this number/email
   is locked out from this IP after too many wrong passwords (django-axes).
2. `PhoneOrEmailBackend` (below): finds the user by mobile number or email and
   checks the password.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend

from .identifiers import normalise_login


def find_user(login: str):
    """The user with this normalised phone or email, or None."""
    User = get_user_model()
    if not login:
        return None
    if "@" in login:
        return User.objects.filter(email__iexact=login).first()
    if login.startswith("+"):
        return User.objects.filter(phone=login).first()
    return None


class PhoneOrEmailBackend(ModelBackend):
    """Sign in with a mobile number or an email address, plus the password.

    Inherits from ModelBackend, so Django's permission checks (used by the admin) and
    the "inactive users can't sign in" rule keep working.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get(get_user_model().USERNAME_FIELD)
        if not username or password is None:
            return None
        user = find_user(normalise_login(str(username)))
        if user is None:
            # Hash the password anyway, so a wrong number takes as long as a wrong
            # password. Otherwise response times would reveal which numbers have accounts.
            get_user_model()().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
