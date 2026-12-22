"""Test data for purchase orders. Names are fictional; GSTINs are made up."""

from decimal import Decimal as D

from apps.businesses.tests.factories import make_business
from apps.gst.models import GstRate
from apps.inventory.tests.factories import main_location, make_item
from apps.purchasing import orders
from apps.suppliers.tests.factories import fake_gstin, make_supplier


def gst_business(name="Shree Ganesh Traders", state="24", **fields):
    """A GST-registered business in Gujarat (by default)."""
    return make_business(
        name=name,
        state=state,
        gst_registered=True,
        gstin=fake_gstin(state, "ZZBPZ0002Z"),
        **fields,
    )


def gst_supplier(business, name="Mehta Steel", state="24", **fields):
    return make_supplier(
        business, name=name, registration="registered", gstin=fake_gstin(state), **fields
    )


def seed_gst_rates() -> None:
    """Put the GST rates back. A `transaction=True` test empties every table when it ends,
    so the rates the migration seeded are gone for transactional tests that run after it."""
    from importlib import import_module

    from django.apps import apps

    import_module("apps.gst.migrations.0002_seed_gst_rates").seed(apps, None)


def rate(value) -> GstRate:
    return GstRate.objects.get(rate=D(value))


def line(item, quantity, price, discount="0", gst=None) -> orders.LineInput:
    return orders.LineInput(
        item=item,
        quantity=D(quantity),
        rate=D(price),
        discount_percent=D(discount),
        gst_rate=D(gst) if gst is not None else None,
    )


def make_order(business, supplier=None, lines=None, by=None, **fields) -> orders.PurchaseOrder:
    supplier = supplier or make_supplier(business, name="Patel Hardware")
    if lines is None:
        cement = make_item(business, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))
        lines = [line(cement, "10", "372")]
    return orders.create_order(
        business=business,
        by=by,
        supplier=supplier,
        deliver_to=main_location(business),
        lines=lines,
        **fields,
    )
