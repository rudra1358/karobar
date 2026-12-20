"""Business pages: switching business, the Activity log, invite links."""

from datetime import datetime, time, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import services as account_services
from apps.accounts.models import User
from apps.core.ratelimit import ratelimit

from . import audit, invites
from .decorators import permission_required
from .forms import ActivityFilterForm, JoinForm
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


# --- Invite links ------------------------------------------------------------------------


@ratelimit("invite", limit=30, window=15 * 60, methods=("GET", "POST"))
def invite(request: HttpRequest, token: str) -> HttpResponse:
    """Someone opened an invite link. Four cases:
    new number -> make an account and join; their account, signed in -> confirm and join;
    their account, signed out -> sign in first; someone else signed in -> explain."""
    found = invites.find_invite(token)
    if found is None:
        return render(request, "businesses/invite_unusable.html", {"reason": "unknown"}, status=404)
    if not found.is_usable:
        return render(
            request, "businesses/invite_unusable.html", {"reason": found.status}, status=410
        )
    context = {"invite": found, "business": found.business}

    if request.user.is_authenticated:
        if request.user.phone != found.phone:
            return render(request, "businesses/invite.html", {**context, "mode": "wrong_person"})
        if request.method == "POST":
            invites.accept(invite=found, user=request.user)
            return _joined(request, found)
        return render(request, "businesses/invite.html", {**context, "mode": "confirm"})

    if User.objects.filter(phone=found.phone).exists():
        sign_in = f"{reverse('accounts:login')}?{urlencode({'next': request.path})}"
        return render(
            request, "businesses/invite.html", {**context, "mode": "sign_in", "sign_in": sign_in}
        )

    form = JoinForm(
        request.POST or None,
        phone=found.phone,
        initial={"full_name": found.name, "language": found.business.default_language},
    )
    if request.method == "POST" and form.is_valid():
        user, _membership = invites.accept_as_new_user(
            invite=found,
            full_name=form.cleaned_data["full_name"],
            password=form.cleaned_data["password"],
            language=form.cleaned_data["language"],
        )
        login(request, user, backend="apps.accounts.backends.PhoneOrEmailBackend")
        response = _joined(request, found)
        account_services.apply_language(response, user.preferred_language)
        return response
    return render(request, "businesses/invite.html", {**context, "mode": "new", "form": form})


def _joined(request: HttpRequest, found) -> HttpResponse:
    request.session[SESSION_KEY] = str(found.business.public_id)
    messages.success(
        request, _("You have joined %(business)s.") % {"business": found.business.name}
    )
    return redirect("core:home")
