"""Hooks that make django-axes count sign-in failures the way people type numbers."""

from .identifiers import normalise_login


def username(request, credentials) -> str:
    """The value axes counts failures against: the normalised phone or email."""
    raw = (credentials or {}).get("username")
    if raw is None and request is not None:
        raw = request.POST.get("username")
    return normalise_login(raw)


def client_str(*args, **kwargs) -> str:
    """How axes names a client in its log lines: never the number or the IP."""
    return "a sign-in client"
