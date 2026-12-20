"""Decorators: functions that wrap a view to run a check before it.

`@staff_required` is for pages only operator staff (Rudra) may open. Anyone else gets
"Page not found", not "Forbidden": a business owner has no reason to learn these pages
exist. Staff must also use two-factor sign-in: without it set up, they are sent to set
it up; with it set up, TwoFactorMiddleware has already asked for this session's code.
"""

from functools import wraps
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse

OPERATOR = "operator"  # required_permission of a @staff_required view (see the harness)


def staff_required(view):
    @wraps(view)
    @login_required
    def wrapped(request, *args, **kwargs):
        if not request.user.is_staff:
            raise Http404
        if not request.user.is_verified():
            query = urlencode({"next": request.get_full_path()})
            return redirect(f"{reverse('accounts:two_factor')}?{query}")
        return view(request, *args, **kwargs)

    wrapped.required_permission = OPERATOR
    return wrapped
