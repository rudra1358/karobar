"""Seed the GST rates (D-018).

A data migration: it changes rows, not tables. It runs once per database, like any
migration. A CA must confirm this list before the pilot (D-018).

- Active (GST 2.0, from 22 September 2025): 0, 0.1, 0.25, 1.5, 3, 5, 18, 40.
- Inactive: 12 and 28. GST 2.0 largely removed them; they stay so old records that
  used them still show the rate, but forms don't offer them.
"""

from decimal import Decimal

from django.db import migrations

ACTIVE = ("0", "0.1", "0.25", "1.5", "3", "5", "18", "40")
INACTIVE = ("12", "28")


def seed(apps, schema_editor):
    GstRate = apps.get_model("gst", "GstRate")
    for rate in ACTIVE:
        GstRate.objects.update_or_create(rate=Decimal(rate), defaults={"is_active": True})
    for rate in INACTIVE:
        GstRate.objects.update_or_create(rate=Decimal(rate), defaults={"is_active": False})


class Migration(migrations.Migration):
    dependencies = [("gst", "0001_gst_rates")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
