"""Business pages: switching business, the Activity log, invite links, first-login setup."""

from datetime import datetime, time, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import services as account_services
from apps.accounts.models import User
from apps.core.ratelimit import ratelimit

from . import audit, invites, services, setup
from .decorators import permission_required
from .forms import ActivityFilterForm, BusinessDetailsForm, InviteForm, JoinForm, LanguageForm
from .middleware import SESSION_KEY
from .models import AuditEvent, Business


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


def share_context(request: HttpRequest, invite, token: str) -> dict:
    """What invite_share.html needs: the link and a ready WhatsApp message."""
    url = invites.link(request, token)
    return {"invite": invite, "link": url, "whatsapp": invites.whatsapp_url(invite, url)}


def make_invite_from_form(request: HttpRequest, form: InviteForm) -> dict | None:
    """Create an invite from a valid InviteForm. Returns the share context, or None after
    putting the service's refusal (team full, already a member) on the form."""
    data = form.cleaned_data
    try:
        invite, token = invites.make_invite(
            business=request.business,
            role=data["role"],
            name=data["name"],
            phone=data["phone"],
            by=request.user,
        )
    except ValidationError as error:
        form.add_error(None, error)
        return None
    return share_context(request, invite, token)


# --- First-login setup ---------------------------------------------------------------------


@permission_required("settings.manage")
def setup_wizard(request: HttpRequest) -> HttpResponse:
    """The owner's three setup steps. Each can be saved, skipped, or left for later."""
    business = request.business
    step = setup.current_step(business, request.POST.get("step") or request.GET.get("step", ""))
    action = request.POST.get("action", "save")
    if request.method == "POST" and action == "later":
        setup.later(business)
        return redirect("core:home")
    if request.method == "POST" and action == "skip":
        setup.skip(business, step)
        return _after_step(business)

    data = request.POST if request.method == "POST" else None
    share = None
    if step == setup.DETAILS:
        # A copy, so a form that fails its checks can't change request.business.
        form = BusinessDetailsForm(data, instance=Business.objects.get(pk=business.pk))
        if data is not None and form.is_valid():
            fields = {name: form.cleaned_data[name] for name in form.Meta.fields}
            services.update_business(business=business, by=request.user, **fields)
            setup.complete(business, step)
            return _after_step(business)
    elif step == setup.LANGUAGE:
        form = LanguageForm(data, initial={"default_language": business.default_language})
        if data is not None and form.is_valid():
            services.update_business(
                business=business,
                by=request.user,
                default_language=form.cleaned_data["default_language"],
            )
            setup.complete(business, step)
            return _after_step(business)
    else:
        form = InviteForm(data, business=business)
        if data is not None and form.is_valid():
            share = make_invite_from_form(request, form)
            if share is not None:
                setup.complete(business, step)
    return render(
        request,
        "businesses/setup.html",
        {
            "form": form,
            "step": step,
            "number": setup.step_number(step),
            "total": len(setup.STEPS),
            "title": setup.TITLES[step],
            "share": share,
        },
    )


def _after_step(business) -> HttpResponse:
    return redirect("businesses:setup" if setup.wizard_due(business) else "core:home")


@require_POST
@permission_required("settings.manage")
def setup_hide(request: HttpRequest) -> HttpResponse:
    """Hide the "Finish setting up" list on Home."""
    setup.hide_checklist(request.business)
    return redirect("core:home")
