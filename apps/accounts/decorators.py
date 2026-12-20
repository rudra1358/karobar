"""Decorators: functions that wrap a view to run a check before it.

`@staff_required` is for pages only operator staff (Rudra) may open. Anyone else gets
"Page not found", not "Forbidden": a business owner has no reason to learn these pages
exist. Two-factor sign-in is added to this check in step 7.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import Http404

OPERATOR = "operator"  # required_permission of a @staff_required view (see the harness)


def staff_required(view):
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise Http404
        return view(request, *args, **kwargs)

    wrapped.required_permission = OPERATOR
    return wrapped
