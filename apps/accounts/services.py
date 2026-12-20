"""Rules about a person's own account. Views call these; they never change a User directly."""

from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.db.models import F
from django.http import HttpRequest, HttpResponse

from .models import User


def log_out_other_devices(user: User, request: HttpRequest | None = None) -> None:
    """Sign this person out on every other phone and browser.

    Adds 1 to session_version, which changes the session fingerprint, so every existing
    session fails its next check. `update_session_auth_hash` then stores the new
    fingerprint in *this* session, so the person stays signed in where they clicked.
    The F() expression adds 1 inside the database, so two clicks at once both count.
    """
    User.objects.filter(pk=user.pk).update(session_version=F("session_version") + 1)
    user.refresh_from_db(fields=["session_version"])
    if request is not None:
        update_session_auth_hash(request, user)


def set_preferred_language(user: User, code: str) -> None:
    """Remember the language this person picked, for every device they sign in on."""
    if code not in dict(settings.LANGUAGES) or code == user.preferred_language:
        return
    user.preferred_language = code
    user.save(update_fields=["preferred_language"])


def apply_language(response: HttpResponse, code: str) -> None:
    """Set the language cookie the same way Django's language switcher does."""
    response.set_cookie(
        settings.LANGUAGE_COOKIE_NAME,
        code,
        max_age=settings.LANGUAGE_COOKIE_AGE,
        path=settings.LANGUAGE_COOKIE_PATH,
        domain=settings.LANGUAGE_COOKIE_DOMAIN,
        secure=settings.LANGUAGE_COOKIE_SECURE,
        httponly=settings.LANGUAGE_COOKIE_HTTPONLY,
        samesite=settings.LANGUAGE_COOKIE_SAMESITE,
    )


def update_profile(user: User, *, full_name: str, email: str, preferred_language: str) -> User:
    """Save the person's own details (Account page). The form has checked them."""
    user.full_name = full_name
    user.email = email
    user.preferred_language = preferred_language
    user.full_clean(exclude=["password"])
    user.save(update_fields=["full_name", "email", "preferred_language"])
    return user
