"""Test data for items and stock. Names are fictional."""

from django_scopes import scope

from apps.inventory import items
from apps.inventory.models import Location, Unit


def unit(business, key="pcs"):
    with scope(business=business):
        return Unit.objects.for_business(business).get(system_key=key)


def main_location(business):
    with scope(business=business):
        return Location.objects.for_business(business).get(is_default=True)


def make_item(business, name="PVC pipe 1 inch", unit_key="pcs", by=None, **fields):
    return items.create_item(
        business=business, by=by, name=name, unit=unit(business, unit_key), **fields
    )
