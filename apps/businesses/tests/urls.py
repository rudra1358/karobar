"""Test-only views for the decorators and the scope (used with @pytest.mark.urls)."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.urls import include, path

from apps.businesses.decorators import member_required, permission_required
from apps.businesses.models import Role


@member_required
def member_page(request):
    # No for_business() on purpose: the scope from the middleware must limit this.
    return HttpResponse(f"roles={Role.objects.count()}")


@permission_required("team.manage")
def team_page(request):
    return HttpResponse("team")


@permission_required("items.view")
def role_detail(request, public_id):
    role = get_object_or_404(Role.objects.for_business(request.business), public_id=public_id)
    return HttpResponse(role.label)


urlpatterns = [
    path("t/member/", member_page, name="t_member"),
    path("t/team/", team_page, name="t_team"),
    path("t/role/<uuid:public_id>/", role_detail, name="t_role"),
    path("", include("config.urls")),
]
