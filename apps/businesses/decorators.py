"""Who may open a business page.

    @member_required                  any active member of the active business
    @permission_required("team.manage")  a member whose role has that permission
    @permission_required("a", "b")        ... or has at least one of these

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


def permission_required(*codes: str):
    if not codes or not permissions.ALL_CODES.issuperset(codes):
        raise ImproperlyConfigured(f"Unknown permission in {codes!r}; see permissions.py.")

    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(request, *args, **kwargs):
            refusal = _refusal(request)
            if refusal is not None:
                return refusal
            if not any(request.membership.has_perm(code) for code in codes):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        wrapped.required_permission = codes[0] if len(codes) == 1 else codes
        return wrapped

    return decorator
