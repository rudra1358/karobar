"""The custom User model.

Why custom, and why now: Django's default User logs in with a `username`. Ours logs in
with a mobile number (staff often have no email). Swapping the user model after the
first migration is a painful, manual job, so it is set up before any table exists
(`AUTH_USER_MODEL = "accounts.User"` in settings).

A model is a Python class that describes one database table: each field is a column.
`makemigrations` turns changes to these classes into migration files; `migrate`
applies them to the database.
"""

import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext_lazy as _
from phonenumber_field.modelfields import PhoneNumberField
from phonenumber_field.phonenumber import to_python


class Language(models.TextChoices):
    """Languages the app is offered in. Each name is written in its own script."""

    ENGLISH = "en", "English"
    GUJARATI = "gu", "ગુજરાતી"
    HINDI = "hi", "हिन्दी"


class UserManager(BaseUserManager["User"]):
    """`User.objects`: creates users the right way (normalised phone and email, hashed password)."""

    use_in_migrations = True

    def _create_user(self, phone, password, **extra_fields):
        number = to_python(phone)
        if not number or not number.is_valid():
            raise ValueError("A valid mobile number is required.")
        email = self.normalize_email(extra_fields.pop("email", "") or "").lower()
        user = self.model(phone=number, email=email, **extra_fields)
        user.set_password(password)  # stores an Argon2 hash, never the password itself
        user.save(using=self._db)
        return user

    def create_user(self, phone, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(phone, password, **extra_fields)

    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self._create_user(phone, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """A person who can log in. Their role in each business is a Membership (Phase 2)."""

    # Stored in E.164 form, e.g. +919876543210. "98765 43210" is read as an Indian number.
    phone = PhoneNumberField(_("mobile number"), unique=True)
    # Optional. Blank means "no email"; uniqueness ignores case and skips blanks (see Meta).
    email = models.EmailField(_("email address"), blank=True, default="")
    full_name = models.CharField(_("full name"), max_length=150)
    preferred_language = models.CharField(
        _("language"), max_length=5, choices=Language, default=Language.ENGLISH
    )
    # Used in URLs instead of the numeric id, which would reveal how many users exist (D-009).
    public_id = models.UUIDField(default=uuid.uuid7, unique=True, editable=False)

    is_active = models.BooleanField(
        _("active"),
        default=True,
        help_text=_("Turn off instead of deleting, so past records keep their author."),
    )
    is_staff = models.BooleanField(
        _("operator staff"),
        default=False,
        help_text=_(
            "Can open the Django admin and the styleguide. "
            "Only for the people who run the app, never for business owners or their staff."
        ),
    )
    date_joined = models.DateTimeField(_("joined"), default=timezone.now)
    # Part of every session's fingerprint (see get_session_auth_hash). Adding 1 signs this
    # person out everywhere else: "Log out on all other devices".
    session_version = models.PositiveIntegerField(default=0, editable=False)
    # Kept in step with the person's django-otp devices by apps/accounts/two_factor.py, so
    # checking "does this person use 2FA?" costs no extra query on every page.
    two_factor_enabled = models.BooleanField(_("two-factor sign-in"), default=False, editable=False)

    objects = UserManager()

    USERNAME_FIELD = "phone"  # what people type to log in
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]  # asked by `createsuperuser`, besides phone and password

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                condition=~models.Q(email=""),
                name="accounts_user_email_ci_unique",
                violation_error_message=_("Someone already uses this email address."),
            ),
        ]

    def __str__(self) -> str:
        return self.full_name or str(self.public_id)

    def clean(self) -> None:
        super().clean()
        self.email = self.__class__.objects.normalize_email(self.email).lower()

    # --- Session fingerprint -----------------------------------------------------------
    # At sign-in Django stores get_session_auth_hash() in the session. On every request
    # it compares the stored value with a fresh one and signs the session out if they
    # differ. Django's own hash covers only the password hash, so changing the password
    # ends other sessions. Ours also covers session_version, so "log out all devices"
    # works without changing the password.

    def _session_hash(self, secret=None) -> str:
        return salted_hmac(
            "karobar.accounts.User.session_hash",
            f"{self.password}:{self.session_version}",
            secret=secret,
            algorithm="sha256",
        ).hexdigest()

    def get_session_auth_hash(self) -> str:
        return self._session_hash()

    def get_session_auth_fallback_hash(self):
        # While the secret key is being rotated, sessions signed with an old key stay valid.
        for fallback_secret in settings.SECRET_KEY_FALLBACKS:
            yield self._session_hash(secret=fallback_secret)
