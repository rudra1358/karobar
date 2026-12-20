"""A deliberately broken view, used only to prove the isolation harness catches leaks."""

from django.http import HttpResponse
from django.urls import include, path
from django_scopes import scopes_disabled

from apps.businesses import services
from apps.businesses.decorators import member_required
from apps.businesses.models import Role
from apps.businesses.permissions import SystemRole
from tests.url_registry import MEMBER, TenantObject


@member_required
def leaky_role(request, public_id):
    with scopes_disabled():  # WRONG on purpose: no business filter
        role = Role.objects.get(public_id=public_id)
    return HttpResponse(role.label)


SPEC = TenantObject(perm=MEMBER, make=lambda b: services.system_role(b, SystemRole.STAFF))

urlpatterns = [
    path("leaky/<uuid:public_id>/", leaky_role, name="leaky_role"),
    path("", include("config.urls")),
]
