"""The operator area: Rudra's pages for running the service (brief Section 8.11).

Everything here looks across businesses, so each view says so with scopes_disabled().
It shows counts only, never a business's records (items, orders, prices). Every change
is written to that business's audit log, so owners can see what support did.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, IntegerField, OuterRef, Subquery
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django_scopes import scopes_disabled

from apps.accounts.decorators import staff_required
from apps.businesses import invites, services
from apps.businesses.models import AuditEvent, Business, Invite, Membership
from apps.businesses.permissions import SystemRole

from .forms import MemberLimitForm, NewBusinessForm


def _count(model, **filters):
    """A subquery counting `model` rows per business, for annotate()."""
    rows = (
        model._base_manager.filter(business=OuterRef("pk"), **filters)
        .order_by()
        .values("business")
        .annotate(n=Count("pk"))
        .values("n")
    )
    return Subquery(rows, output_field=IntegerField())


@staff_required
def business_list(request: HttpRequest) -> HttpResponse:
    with scopes_disabled():
        businesses = list(
            Business.objects.annotate(members=_count(Membership, is_active=True)).order_by(
                "-created_at"
            )
        )
    return render(request, "operator/business_list.html", {"businesses": businesses})


@staff_required
def business_create(request: HttpRequest) -> HttpResponse:
    form = NewBusinessForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        business = services.create_business(
            name=data["name"],
            city=data["city"],
            state=data["state"],
            default_language=data["default_language"],
            created_by=request.user,
        )
        return _owner_invite(request, business, data["owner_name"], data["owner_phone"])
    return render(request, "operator/business_create.html", {"form": form})


def _owner_invite(request, business, name, phone) -> HttpResponse:
    role = services.system_role(business, SystemRole.OWNER)
    invite, token = invites.make_invite(
        business=business, role=role, name=name, phone=phone, by=request.user
    )
    url = invites.link(request, token)
    return render(
        request,
        "operator/owner_invite.html",
        {
            "business": business,
            "invite": invite,
            "link": url,
            "whatsapp": invites.whatsapp_url(invite, url),
        },
    )


def _business(public_id) -> Business:
    with scopes_disabled():
        return get_object_or_404(Business, public_id=public_id)


@staff_required
def business_detail(request: HttpRequest, public_id) -> HttpResponse:
    business = _business(public_id)
    with scopes_disabled():
        usage = {
            "members": Membership.objects.filter(business=business, is_active=True).count(),
            "pending_invites": sum(
                1 for i in Invite.objects.filter(business=business) if i.is_usable
            ),
            "events": AuditEvent.objects.filter(business=business).count(),
        }
        owner_invites = [
            i
            for i in Invite.objects.filter(
                business=business, role__system_key=SystemRole.OWNER
            ).order_by("-created_at")
        ]
    return render(
        request,
        "operator/business_detail.html",
        {
            "business": business,
            "usage": usage,
            "owner_invites": owner_invites,
            "limit_form": MemberLimitForm(initial={"max_members": business.max_members}),
        },
    )


@staff_required
@require_POST
def business_status(request: HttpRequest, public_id) -> HttpResponse:
    business = _business(public_id)
    wanted = request.POST.get("status")
    if wanted in (Business.Status.ACTIVE, Business.Status.SUSPENDED):
        services.set_status(business=business, status=wanted, by=request.user)
    return redirect("operator:business_detail", public_id=business.public_id)


@staff_required
@require_POST
def business_limit(request: HttpRequest, public_id) -> HttpResponse:
    business = _business(public_id)
    form = MemberLimitForm(request.POST)
    if form.is_valid():
        try:
            services.set_member_limit(
                business=business, limit=form.cleaned_data["max_members"], by=request.user
            )
            return redirect("operator:business_detail", public_id=business.public_id)
        except ValidationError as error:
            form.add_error("max_members", error)
    return render(
        request,
        "operator/business_detail.html",
        {"business": business, "usage": None, "owner_invites": [], "limit_form": form},
        status=400,
    )


@staff_required
@require_POST
def owner_invite(request: HttpRequest, public_id) -> HttpResponse:
    """A new owner invite for an existing business (the first one was lost or expired)."""
    business = _business(public_id)
    name, phone = request.POST.get("name", ""), request.POST.get("phone", "")
    with scopes_disabled():
        previous = (
            Invite.objects.filter(business=business, role__system_key=SystemRole.OWNER)
            .order_by("-created_at")
            .first()
        )
    if previous is None:
        return redirect("operator:business_detail", public_id=business.public_id)
    try:
        return _owner_invite(request, business, name or previous.name, phone or previous.phone)
    except ValidationError as error:  # e.g. that person has joined already
        messages.error(request, error.messages[0])
        return redirect("operator:business_detail", public_id=business.public_id)
