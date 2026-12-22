"""Business pages: switching business, the Activity log, invite links, first-login setup,
the Team page."""

from datetime import datetime, time, timedelta
from functools import reduce
from operator import or_
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.db.models.functions import Lower
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import services as account_services
from apps.accounts.models import User
from apps.core import whatsapp
from apps.core.ratelimit import ratelimit

from . import audit, invites, services, setup
from .decorators import permission_required
from .forms import (
    AREA_PREFIXES,
    ActivityFilterForm,
    BusinessDetailsForm,
    BusinessSettingsForm,
    InviteForm,
    JoinForm,
    LanguageForm,
    PurchaseSettingsForm,
    RoleForm,
)
from .idempotency import AlreadySaved
from .middleware import SESSION_KEY
from .models import AuditEvent, Business, Invite, Membership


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
            prefixes = AREA_PREFIXES.get(data["area"], (f"{data['area']}.",))
            events = events.filter(reduce(or_, (Q(action__startswith=p) for p in prefixes)))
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
    # Written in the person's own language: the next page will be in it.
    with translation.override(request.user.preferred_language):
        text = _("You have joined %(business)s.") % {"business": found.business.name}
    messages.success(request, text)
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
    """The owner's four setup steps. Each can be saved, skipped, or left for later.

    The units (language step) and items step use apps/inventory's forms and services,
    imported inside the view: inventory builds on businesses, not the other way round."""
    from apps.inventory import catalogue, items
    from apps.inventory.forms import QuickItemFormSet, QuickItemsForm, UnitsForm

    business = request.business
    step = setup.current_step(business, request.POST.get("step") or request.GET.get("step", ""))
    action = request.POST.get("action", "save")
    if request.method == "POST" and action == "later":
        setup.later(business)
        return redirect("core:home")
    if request.method == "POST" and action == "skip":
        setup.skip(business, step)
        return _after_step(business)

    # Back from importing a file at the items step: the step is done.
    imported = request.method == "GET" and "step" not in request.GET
    if step == setup.ITEMS and imported and setup.has_items(business):
        setup.complete(business, step)
        return _after_step(business)
    data = request.POST if request.method == "POST" else None
    share = units_form = formset = None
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
        units_form = UnitsForm(data, business=business)
        if data is not None and form.is_valid() and units_form.is_valid():
            services.update_business(
                business=business,
                by=request.user,
                default_language=form.cleaned_data["default_language"],
            )
            catalogue.choose_units(
                business=business, by=request.user, chosen=units_form.cleaned_data["units"]
            )
            setup.complete(business, step, also=(setup.UNITS,))
            return _after_step(business)
    elif step == setup.ITEMS:
        form = QuickItemsForm(data)
        formset = QuickItemFormSet(data, prefix="items", form_kwargs={"business": business})
        if data is not None and form.is_valid() and formset.is_valid():
            filled = [row for row in formset if row.has_changed()]
            if not filled:
                form.add_error(None, _("Enter at least one item, or skip this step."))
            else:
                try:
                    items.add_items(
                        business=business,
                        by=request.user,
                        rows=[row.cleaned_data for row in filled],
                        key=form.cleaned_data["form_key"],
                    )
                except AlreadySaved:
                    pass  # a double tap: the first one added them
                except items.RowProblem as problem:
                    row, error = filled[problem.index], problem.error
                    fields = getattr(error, "error_dict", {}).keys()
                    row.add_error(None, error if set(fields) <= set(row.fields) else error.messages)
                    filled = None
                if filled is not None:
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
            "units_form": units_form,
            "formset": formset,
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


# --- Team ----------------------------------------------------------------------------------


@permission_required("team.manage")
def team(request: HttpRequest) -> HttpResponse:
    """Everyone in the business, and the invites still waiting."""
    business = request.business
    members = (
        Membership.objects.for_business(business)
        .select_related("user", "role")
        .order_by("-is_active", Lower("user__full_name"))
    )
    waiting = (
        Invite.objects.for_business(business)
        .select_related("role")
        .filter(accepted_at=None, revoked_at=None, expires_at__gt=timezone.now())
        .order_by("-created_at")
    )
    return render(
        request,
        "businesses/team.html",
        {
            "active": [m for m in members if m.is_active],
            "turned_off": [m for m in members if not m.is_active],
            "waiting": waiting,
            "counted": services.people_counted(business),
        },
    )


@permission_required("team.manage")
def team_invite(request: HttpRequest) -> HttpResponse:
    form = InviteForm(request.POST or None, business=request.business)
    share = None
    if request.method == "POST" and form.is_valid():
        share = make_invite_from_form(request, form)
    return render(request, "businesses/team_invite.html", {"form": form, "share": share})


def _member(request: HttpRequest, public_id) -> Membership:
    """One membership of the active business; another business's ID is a 404."""
    return get_object_or_404(
        Membership.objects.for_business(request.business).select_related("user", "role"),
        public_id=public_id,
    )


@permission_required("team.manage")
def team_member(request: HttpRequest, public_id) -> HttpResponse:
    member = _member(request, public_id)
    return _member_page(
        request,
        member,
        RoleForm(initial={"role": member.role.public_id}, business=request.business),
    )


def _member_page(request, member, role_form, status=200) -> HttpResponse:
    return render(
        request,
        "businesses/team_member.html",
        {
            "member": member,
            "role_form": role_form,
            "is_me": member.user_id == request.user.pk,
            "link_refusal": services.sign_in_link_refusal(member),
        },
        status=status,
    )


@require_POST
@permission_required("team.manage")
def team_role(request: HttpRequest, public_id) -> HttpResponse:
    member = _member(request, public_id)
    form = RoleForm(request.POST, business=request.business)
    if form.is_valid():
        try:
            services.change_role(membership=member, role=form.cleaned_data["role"], by=request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(
                request,
                _("%(name)s is now %(role)s.")
                % {"name": member.user.full_name, "role": form.cleaned_data["role"].label},
            )
            return _back_to_team(request, member)
    return _member_page(request, member, form, status=400)


@require_POST
@permission_required("team.manage")
def team_turn_off(request: HttpRequest, public_id) -> HttpResponse:
    member = _member(request, public_id)
    try:
        services.deactivate_member(membership=member, by=request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("businesses:team_member", public_id=member.public_id)
    messages.success(
        request, _("%(name)s can't open this business any more.") % {"name": member.user.full_name}
    )
    return _back_to_team(request, member)


@require_POST
@permission_required("team.manage")
def team_turn_on(request: HttpRequest, public_id) -> HttpResponse:
    member = _member(request, public_id)
    try:
        services.reactivate_member(membership=member, by=request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("businesses:team_member", public_id=member.public_id)
    messages.success(
        request, _("%(name)s can open this business again.") % {"name": member.user.full_name}
    )
    return redirect("businesses:team")


def _back_to_team(request: HttpRequest, member) -> HttpResponse:
    """Back to the Team page, unless the owner just took Team away from themselves."""
    if member.user_id == request.user.pk:
        return redirect("core:home")
    return redirect("businesses:team")


@require_POST
@permission_required("team.manage")
def team_invite_cancel(request: HttpRequest, public_id) -> HttpResponse:
    found = get_object_or_404(Invite.objects.for_business(request.business), public_id=public_id)
    invites.revoke(invite=found, by=request.user)
    messages.success(
        request,
        _("The invite for %(name)s was cancelled. Its link no longer works.")
        % {"name": found.name},
    )
    return redirect("businesses:team")


@require_POST
@permission_required("team.manage")
def team_sign_in_link(request: HttpRequest, public_id) -> HttpResponse:
    """A one-time link for someone who forgot their password, to send on WhatsApp."""
    member = _member(request, public_id)
    try:
        parts = services.make_sign_in_link(membership=member, by=request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("businesses:team_member", public_id=member.public_id)
    url = request.build_absolute_uri(reverse("accounts:new_password", kwargs=parts))
    user = member.user
    with translation.override(user.preferred_language):
        text = _(
            "Hello %(name)s, open this link to choose a new password for %(product)s. "
            "It works once, within 3 days: %(url)s"
        ) % {"name": user.full_name, "product": settings.PRODUCT_NAME, "url": url}
    return render(
        request,
        "businesses/team_sign_in_link.html",
        {"member": member, "link": url, "whatsapp": whatsapp.message_link(user.phone, text)},
    )


# --- Settings ------------------------------------------------------------------------------


@permission_required("settings.manage")
def business_settings(request: HttpRequest) -> HttpResponse:
    """The business's details and language. More settings join this page in later phases."""
    business = request.business
    form = BusinessSettingsForm(request.POST or None, instance=Business.objects.get(pk=business.pk))
    if request.method == "POST" and form.is_valid():
        fields = {name: form.cleaned_data[name] for name in form.Meta.fields}
        services.update_business(business=business, by=request.user, **fields)
        # The same answers as the first two setup steps: tick them off the checklist.
        setup.complete(business, setup.DETAILS)
        setup.complete(business, setup.LANGUAGE)
        messages.success(request, _("The business details are saved."))
        return redirect("businesses:settings")
    # The Stock part posts to inventory:stock_rules (apps/inventory/catalogue_views.py).
    from apps.inventory.forms import StockRulesForm

    stock_form = StockRulesForm(initial={"allow_negative_stock": business.allow_negative_stock})
    purchase_form = PurchaseSettingsForm(instance=Business.objects.get(pk=business.pk))
    return render(
        request,
        "businesses/settings.html",
        {"form": form, "stock_form": stock_form, "purchase_form": purchase_form},
    )


@require_POST
@permission_required("settings.manage")
def purchase_settings(request: HttpRequest) -> HttpResponse:
    """The "Purchase orders" part of the Settings page posts here."""
    business = request.business
    form = PurchaseSettingsForm(request.POST, instance=Business.objects.get(pk=business.pk))
    if form.is_valid():
        fields = {name: form.cleaned_data[name] for name in form.Meta.fields}
        services.set_purchase_rules(business=business, by=request.user, **fields)
        messages.success(request, _("The purchase order settings are saved."))
        return redirect(reverse("businesses:settings") + "#purchase-h")
    from apps.inventory.forms import StockRulesForm

    return render(
        request,
        "businesses/settings.html",
        {
            "form": BusinessSettingsForm(instance=Business.objects.get(pk=business.pk)),
            "stock_form": StockRulesForm(
                initial={"allow_negative_stock": business.allow_negative_stock}
            ),
            "purchase_form": form,
        },
        status=400,
    )
