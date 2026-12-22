"""Give businesses created before Phase 3 their "Main" location and the standard units.

New businesses get them from inventory.services.prepare_business(), called when the
business is created. This migration does the same for the ones that already exist.
Migrations use "historical" models (apps.get_model), not our model classes, because
the code may change later while this migration must keep working as written.
"""

from django.db import migrations
from django.utils import translation

UNIT_KEYS = {
    # key: allows_decimal (copied, not imported: see the note above)
    "pcs": False, "kg": True, "g": True, "litre": True, "ml": True, "metre": True,
    "box": False, "packet": False, "dozen": True, "bag": False, "bundle": False,
    "roll": False, "set": False, "pair": False, "quintal": True, "ton": True,
}  # fmt: skip


def add_defaults(apps, schema_editor):
    Business = apps.get_model("businesses", "Business")
    Location = apps.get_model("inventory", "Location")
    Unit = apps.get_model("inventory", "Unit")
    for business in Business.objects.all():
        if not Location.objects.filter(business=business).exists():
            with translation.override(business.default_language):
                name = translation.gettext("Main")
            Location.objects.create(business=business, name=name, is_default=True)
        existing = set(Unit.objects.filter(business=business).values_list("system_key", flat=True))
        Unit.objects.bulk_create(
            Unit(business=business, system_key=key, allows_decimal=decimal)
            for key, decimal in UNIT_KEYS.items()
            if key not in existing
        )


class Migration(migrations.Migration):
    dependencies = [("inventory", "0002_movements_never_change")]

    operations = [migrations.RunPython(add_defaults, migrations.RunPython.noop)]
