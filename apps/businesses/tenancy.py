"""The base for every model that belongs to one business (a "tenant").

Many businesses share one database and the same tables (D-006). What keeps them apart:

1. Every tenant model has a non-null `business` foreign key.
2. Code fetches rows with `Model.objects.for_business(business)`, and a single object
   with `get_object_or_404(Model.objects.for_business(b), public_id=...)`. An ID from
   another business is simply not found: 404, never 403, so nobody learns it exists.
3. A safety net from django-scopes: `Model.objects` refuses to run a query unless a
   business scope is active. The tenant middleware (Phase 2 step 4) activates it for
   each request. In a management command or a test, wrap the code in
   `with scope(business=b):`. A forgotten filter becomes an error, not a data leak.
   Inside a scope, queries are filtered to that business even if `for_business()`
   was forgotten.

The operator area (Rudra) is the only place that looks across businesses, and it says
so explicitly with `scopes_disabled()`.
"""

import uuid

from django.conf import settings
from django.db import models
from django_scopes import ScopedManager


class TenantQuerySet(models.QuerySet):
    def for_business(self, business):
        if business is None:
            raise ValueError("for_business() needs a business, not None.")
        return self.filter(business=business)


TenantManager = models.Manager.from_queryset(TenantQuerySet)


def tenant_manager():
    """`objects` for a tenant model: for_business() plus the django-scopes guard."""
    return ScopedManager(business="business", _manager_class=TenantManager)


class TenantModel(models.Model):
    """Fields every tenant model has (brief Section 7, "Common fields")."""

    business = models.ForeignKey(
        "businesses.Business", on_delete=models.PROTECT, related_name="+", editable=False
    )
    # What URLs show (D-009). The bigint `id` never leaves the server.
    public_id = models.UUIDField(default=uuid.uuid7, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    # Users are never deleted (they're deactivated), so PROTECT is safe here.
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        editable=False,
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        editable=False,
    )

    objects = tenant_manager()

    class Meta:
        abstract = True
