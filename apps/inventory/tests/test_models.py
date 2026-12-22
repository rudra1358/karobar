"""The inventory models: defaults for a new business, rules the database enforces."""

from decimal import Decimal

import pytest
from django.apps import apps as django_apps
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import translation
from django_scopes import scope, scopes_disabled

from apps.businesses.models import Business
from apps.businesses.tests.factories import make_business
from apps.inventory import items
from apps.inventory.models import Location, MovementKind, StockMovement, Unit
from apps.inventory.services import prepare_business
from apps.inventory.tests.factories import main_location, make_item, unit

pytestmark = pytest.mark.django_db

INVENTORY_MIGRATION = "apps.inventory.migrations.0003_default_location_and_units"


def test_a_new_business_gets_a_main_location_and_the_standard_units(business):
    with scope(business=business):
        locations = list(Location.objects.for_business(business))
        keys = set(Unit.objects.for_business(business).values_list("system_key", flat=True))
    assert [(loc.name, loc.is_default) for loc in locations] == [("Main", True)]
    assert len(keys) == 16
    assert {"pcs", "kg", "litre", "dozen", "quintal"} <= keys


def test_the_main_location_is_named_in_the_business_language():
    business = make_business(default_language="gu")
    assert main_location(business).name == "મુખ્ય"


def test_prepare_business_can_run_twice(business):
    prepare_business(business)
    with scope(business=business):
        assert Location.objects.for_business(business).count() == 1
        assert Unit.objects.for_business(business).count() == 16


def test_the_migration_gives_older_businesses_their_defaults():
    module = __import__(INVENTORY_MIGRATION, fromlist=["add_defaults"])
    older = Business.objects.create(name="Older Traders")  # skips the service on purpose
    with scopes_disabled():  # migrations use plain managers; the real models need this
        module.add_defaults(django_apps, None)
    with scope(business=older):
        assert Location.objects.for_business(older).filter(is_default=True).count() == 1
        assert Unit.objects.for_business(older).count() == 16


def test_system_units_show_translated_names_and_symbols(business):
    pieces = unit(business, "pcs")
    assert (pieces.label, pieces.short) == ("Pieces", "pcs")
    assert not pieces.allows_decimal and unit(business, "kg").allows_decimal
    with translation.override("gu"):
        assert pieces.label != "Pieces"


def test_a_business_has_one_default_location(business):
    with pytest.raises(IntegrityError), transaction.atomic():
        Location.objects.create(business=business, name="Godown", is_default=True)


def test_location_names_are_unique_ignoring_case(business):
    with pytest.raises(IntegrityError), transaction.atomic():
        Location.objects.create(business=business, name="MAIN")


def test_item_codes_are_made_in_order(business):
    first, second = make_item(business, "Cement"), make_item(business, "Sand")
    assert (first.code, second.code) == ("ITEM-0001", "ITEM-0002")


def test_a_made_code_skips_one_typed_by_hand(business):
    make_item(business, "Cement", code="item-0001")
    assert make_item(business, "Sand").code == "ITEM-0002"


@pytest.mark.parametrize(("field", "value"), [("name", "pvc PIPE 1 INCH"), ("code", "item-0001")])
def test_names_and_codes_are_unique_ignoring_case(business, field, value):
    make_item(business)
    fields = {"name": "Other", field: value}
    with pytest.raises(ValidationError) as error:
        make_item(business, **fields)
    assert field in error.value.message_dict


def test_another_business_may_use_the_same_name_and_code(business):
    make_item(business, code="A-1")
    make_item(make_business(name="Other"), code="A-1")


def test_search_text_follows_name_local_name_and_code(business):
    item = make_item(business, "Cement 50 kg", local_name="સિમેન્ટ", code="CEM-50")
    assert item.search_text == "cement 50 kg સિમેનટ cem-50"
    item.local_name = "सीमेंट"
    item.save(update_fields=["local_name"])  # search_text is saved with it
    item.refresh_from_db()
    assert item.search_text == "cement 50 kg सीमेंट cem-50"


def test_a_unit_from_another_business_is_refused(business):
    other = make_business(name="Other")
    with pytest.raises(ValidationError) as error:
        items.create_item(business=business, by=None, name="X", unit=unit(other))
    assert "unit" in error.value.message_dict


def _movement(business, item, quantity="5"):
    return StockMovement.objects.create(
        business=business,
        item=item,
        location=main_location(business),
        kind=MovementKind.STOCK_IN_OTHER,
        quantity=Decimal(quantity),
        balance_after=Decimal(quantity),
        posting="018f0000-0000-7000-8000-000000000000",
    )


def test_a_movement_refuses_to_be_changed_or_deleted(business):
    with scope(business=business):
        movement = _movement(business, make_item(business))
        movement.note = "changed"
        with pytest.raises(ValueError):
            movement.save()
        with pytest.raises(ValueError):
            movement.delete()


@pytest.mark.parametrize("change", ["update", "delete"])
def test_the_database_blocks_changes_that_skip_the_model(business, change):
    with scope(business=business):
        _movement(business, make_item(business))
        movements = StockMovement.objects.for_business(business)
        with pytest.raises(IntegrityError, match="never changed or deleted"), transaction.atomic():
            if change == "update":
                movements.update(quantity=Decimal("500"))
            else:
                movements.delete()
        assert movements.get().quantity == Decimal("5")


def test_a_movement_cannot_be_zero(business):
    with scope(business=business), pytest.raises(IntegrityError), transaction.atomic():
        _movement(business, make_item(business), quantity="0")
