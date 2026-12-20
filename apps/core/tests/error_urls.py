"""A URLconf for tests only: the real URLs plus views that fail on purpose."""

from django.core.exceptions import PermissionDenied, SuspiciousOperation
from django.urls import path

from config.urls import handler500
from config.urls import urlpatterns as real_urlpatterns


def boom(request):
    raise RuntimeError("secret detail that must not reach the page")


def forbidden(request):
    raise PermissionDenied("internal reason")


def suspicious(request):
    raise SuspiciousOperation("internal reason")


urlpatterns = [
    path("test-errors/500/", boom),
    path("test-errors/403/", forbidden),
    path("test-errors/400/", suspicious),
    *real_urlpatterns,
]

__all__ = ["handler500", "urlpatterns"]
