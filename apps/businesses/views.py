"""Business pages. This step: switching between businesses."""

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from .middleware import SESSION_KEY


@require_POST
@login_required
def switch_business(request: HttpRequest) -> HttpResponse:
    """Make another of the person's businesses the active one.

    Not @member_required: someone whose current business is paused must still be able to
    switch to another. The business must be one of *their* memberships, else 404.
    """
    wanted = request.POST.get("business", "")
    if not any(str(m.business.public_id) == wanted for m in request.memberships):
        raise Http404
    request.session[SESSION_KEY] = wanted
    return redirect("core:home")
