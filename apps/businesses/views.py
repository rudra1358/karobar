"""Business pages: switching business, the Activity log."""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import audit
from .decorators import permission_required
from .forms import ActivityFilterForm
from .middleware import SESSION_KEY
from .models import AuditEvent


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


# --- Activity log ----------------------------------------------------------------------

ACTIVITY_PER_PAGE = 50


@permission_required("audit.view")
def activity(request: HttpRequest) -> HttpResponse:
    """Who did what in this business, newest first. Owners only."""
    business = request.business
    zone = ZoneInfo(business.timezone)
    form = ActivityFilterForm(request.GET or None, business=business)
    events = (
        AuditEvent.objects.for_business(business)
        .select_related("created_by")
        .order_by("-created_at", "-id")
    )
    if form.is_valid():
        data = form.cleaned_data
        if data["person"]:
            events = events.filter(created_by__public_id=data["person"])
        if data["area"]:
            events = events.filter(action__startswith=f"{data['area']}.")
        # Dates are days in the business's own time zone, not the server's.
        if data["since"]:
            start = datetime.combine(data["since"], time.min, tzinfo=zone)
            events = events.filter(created_at__gte=start)
        if data["until"]:
            end = datetime.combine(data["until"] + timedelta(days=1), time.min, tzinfo=zone)
            events = events.filter(created_at__lt=end)
    page = Paginator(events, ACTIVITY_PER_PAGE).get_page(request.GET.get("page"))
    rows = [{"event": e, "text": audit.describe(e), "changes": audit.change_lines(e)} for e in page]
    query = request.GET.copy()
    query.pop("page", None)
    return render(
        request,
        "businesses/activity.html",
        {"form": form, "page": page, "rows": rows, "query": query.urlencode(), "zone": zone},
    )
