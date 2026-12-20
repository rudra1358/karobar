"""Who may open a business page.

    @member_required                  any active member of the active business
    @permission_required("team.manage")  a member whose role has that permission

Both send people who aren't signed in to the sign-in page. A signed-in person with no
business sees "You're not part of a business yet"; a member of a paused business sees
"This business is paused". A member without the permission gets the 403 page.

Each decorated view remembers what it requires (`view.required_permission`), so the
isolation harness (tests/) can check the URL registry says the same.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured, PermissionDenied
from django.shortcuts import render

from . import permissions

MEMBER = "member"  # required_permission of a @member_required view


def _refusal(request):
    if request.paused_business is not None:
        return render(
            request, "businesses/paused.html", {"paused": request.paused_business}, status=403
        )
    if request.business is None:
        return render(request, "businesses/no_business.html", status=403)
    return None


def member_required(view):
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        refusal = _refusal(request)
        if refusal is not None:
            return refusal
        return view(request, *args, **kwargs)

    wrapped.required_permission = MEMBER
    return wrapped


def permission_required(code: str):
    if code not in permissions.ALL_CODES:
        raise ImproperlyConfigured(f"Unknown permission {code!r}; see permissions.py.")

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            refusal = _refusal(request)
            if refusal is not None:
                return refusal
            if not request.membership.has_perm(code):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        wrapped.required_permission = code
        return wrapped

    return decorator
