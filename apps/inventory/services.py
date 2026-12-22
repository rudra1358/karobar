"""Business rules for items and stock. Views call these; they never save these models
directly. Each function runs in one transaction and writes its Activity log entry.

This step holds the setup a new business needs. The stock service (stock in, out,
counts, transfers) joins it in the next step.
"""

from django.db import transaction
from django.utils import translation
from django_scopes import scope

from . import units
from .models import Location, Unit


@transaction.atomic
def prepare_business(business, by=None) -> None:
    """A new business's "Main" location and standard units. Safe to run twice."""
    with scope(business=business):
        if not Location.objects.for_business(business).exists():
            with translation.override(business.default_language):
                name = translation.gettext("Main")
            Location.objects.create(business=business, name=name, is_default=True, created_by=by)
        existing = set(
            Unit.objects.for_business(business)
            .exclude(system_key="")
            .values_list("system_key", flat=True)
        )
        Unit.objects.bulk_create(
            Unit(
                business=business,
                system_key=unit.key,
                allows_decimal=unit.allows_decimal,
                created_by=by,
            )
            for unit in units.SYSTEM_UNITS
            if unit.key not in existing
        )
