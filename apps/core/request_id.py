"""A short reference code for every request, like "7F3K-9QX2".

The error page shows it, the `X-Request-ID` response header carries it, and every
log line written while the request runs starts with it. When an owner sends a
screenshot of an error page, search the logs for the code to find what happened.

How it reaches the log lines: the middleware stores the code in a *context
variable* (a value that belongs to the current request only, even when several
requests run at once), and `RequestIDFilter` copies it onto each log record.

The code is cleared when Django sends its `request_finished` signal, not when the
middleware returns: Django writes its own "Not Found: /x" line after the response
has passed back out through all middleware, and that line needs the code too.
"""

import contextvars
import logging
import re
import secrets

from django.http import HttpRequest, HttpResponse

from .ratelimit import client_ip

# No 0/O, 1/I/L or U: the code is read aloud and typed from screenshots.
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
_NO_REQUEST = "-"

_current: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default=_NO_REQUEST)
# The visitor's IP address and browser, for the audit log (apps/businesses/audit.py), so
# services can record them without being handed the request.
_client: contextvars.ContextVar[tuple[str, str]] = contextvars.ContextVar(
    "request_client", default=("", "")
)


def new_request_id() -> str:
    """Eight random characters in two groups of four: "7F3K-9QX2"."""
    code = "".join(secrets.choice(_ALPHABET) for _ in range(8))
    return f"{code[:4]}-{code[4:]}"


def current_request_id() -> str:
    """The code of the request being handled, or "-" outside a request."""
    return _current.get()


def current_client() -> tuple[str, str]:
    """(IP address, browser) of the request being handled, or ("", "") outside one."""
    return _client.get()


class RequestIDMiddleware:
    """Gives each request a new code. It is first in MIDDLEWARE, so it wraps everything.

    We always make our own code and ignore any `X-Request-ID` the browser sends,
    so nobody can choose the code that appears in our logs.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request_id = new_request_id()
        request.request_id = request_id
        _current.set(request_id)
        _client.set((client_ip(request), request.headers.get("User-Agent", "")[:300]))
        # Everything after this middleware runs inside this call, including the
        # 500 error page when a view raises.
        response = self.get_response(request)
        response["X-Request-ID"] = request_id
        return response


def clear_request_id(**kwargs) -> None:
    """Receiver for `request_finished` (connected in CoreConfig.ready)."""
    _current.set(_NO_REQUEST)
    _client.set(("", ""))


class RequestIDFilter(logging.Filter):
    """Adds `record.request_id` so the log format can print it."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _current.get()
        return True


# Pages opened with a secret in the address: PDF links, invites, new-password links.
_SECRET_PATHS = re.compile(r"(/(?:p|invite|sign-in/new-password/[^/\s]+)/)[^/\s]+")


def hide_link_tokens(text: str) -> str:
    return _SECRET_PATHS.sub(r"\1[hidden]", text)


class HideLinkTokensFilter(logging.Filter):
    """Django logs the path of a page that failed ("Not Found: /p/<token>/"). Whoever reads
    the log could open the link, so the token is cut out: "Not Found: /p/[hidden]/"."""

    def filter(self, record: logging.LogRecord) -> bool:
        text = record.getMessage()
        hidden = hide_link_tokens(text)
        if hidden != text:
            record.msg, record.args = hidden, ()
        return True
