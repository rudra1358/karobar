"""Error pages that Django's defaults can't do for us.

Django renders 400.html, 403.html and 404.html itself. We replace two handlers:

- `server_error` (500): adds the request's reference code to the page.
- `csrf_failure` (403 when a form's security token is missing or old).

Both render without the database or context processors, so they still work when
those are what broke. Error details go to the log, never to the page.
"""

from django.http import HttpRequest, HttpResponseForbidden, HttpResponseServerError
from django.template import loader
from django.views.decorators.csrf import requires_csrf_token


def _reference(request: HttpRequest) -> str:
    return getattr(request, "request_id", "")


@requires_csrf_token
def server_error(request: HttpRequest) -> HttpResponseServerError:
    """500: something failed on our side. Django has already logged the traceback."""
    body = loader.get_template("500.html").render({"request_id": _reference(request)})
    return HttpResponseServerError(body)


def csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponseForbidden:
    """403 for a failed CSRF check: usually a form left open too long.

    `reason` is technical ("CSRF token missing"). Django logs it to
    `django.security.csrf`; the person sees only what to do next.
    """
    body = loader.get_template("403_csrf.html").render({"request_id": _reference(request)})
    return HttpResponseForbidden(body)
