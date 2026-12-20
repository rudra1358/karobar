"""The Roles page: the standard roles (read-only) and the business's own roles.

Owner-only (team.manage), like the Team page it hangs off.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from . import permissions, roles
from .decorators import permission_required
from .forms import RoleEditForm, roles_for_choosing
from .models import Role


@permission_required("team.manage")
def role_list(request: HttpRequest) -> HttpResponse:
    business = request.business
    counted = Count("memberships", filter=Q(memberships__is_active=True))
    current = list(roles_for_choosing(business).annotate(people=counted))
    for role in current:
        role.description = permissions.SystemRole.DESCRIPTIONS.get(role.system_key, "")
    archived = (
        Role.objects.for_business(business)
        .filter(is_archived=True)
        .annotate(people=counted)
        .order_by("name")
    )
    return render(
        request,
        "businesses/role_list.html",
        {
            "current": current,
            "archived": archived,
        },
    )


@permission_required("team.manage")
def role_create(request: HttpRequest) -> HttpResponse:
    form = RoleEditForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            role = roles.create_role(
                business=request.business,
                name=form.cleaned_data["name"],
                permissions=form.cleaned_data["permissions"],
                by=request.user,
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, _("The role %(name)s is ready.") % {"name": role.name})
            return redirect("businesses:roles")
    return render(request, "businesses/role_form.html", {"form": form, "role": None})


def _role(request: HttpRequest, public_id) -> Role:
    return get_object_or_404(Role.objects.for_business(request.business), public_id=public_id)


@permission_required("team.manage")
def role_detail(request: HttpRequest, public_id) -> HttpResponse:
    """A standard role: what it can do. A custom role: the same, as a form to change."""
    role = _role(request, public_id)
    if role.system_key:
        allowed = [p for p in permissions.CATALOGUE if role.has_perm(p.code)]
        groups = [
            (module.label, [p for p in allowed if p.module == module.key])
            for module in permissions.MODULES
        ]
        return render(
            request,
            "businesses/role_system.html",
            {
                "role": role,
                "description": permissions.SystemRole.DESCRIPTIONS[role.system_key],
                "groups": [(label, perms) for label, perms in groups if perms],
            },
        )
    initial = {"name": role.name, "permissions": role.permissions}
    form = RoleEditForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            roles.update_role(
                role=role,
                name=form.cleaned_data["name"],
                permissions=form.cleaned_data["permissions"],
                by=request.user,
            )
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, _("The role %(name)s is saved.") % {"name": role.name})
            return redirect("businesses:roles")
    return render(
        request,
        "businesses/role_form.html",
        {"form": form, "role": role, "people": roles.people_with(role)},
    )


@require_POST
@permission_required("team.manage")
def role_archive(request: HttpRequest, public_id) -> HttpResponse:
    role = _role(request, public_id)
    try:
        roles.archive_role(role=role, by=request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("businesses:role_detail", public_id=role.public_id)
    messages.success(request, _("The role %(name)s is archived.") % {"name": role.name})
    return redirect("businesses:roles")


@require_POST
@permission_required("team.manage")
def role_restore(request: HttpRequest, public_id) -> HttpResponse:
    role = _role(request, public_id)
    roles.restore_role(role=role, by=request.user)
    messages.success(request, _("The role %(name)s can be given again.") % {"name": role.name})
    return redirect("businesses:roles")
