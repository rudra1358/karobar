"""Units, categories, locations and the stock rule: services and pages."""

from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django_scopes import scope

from apps.businesses.models import AuditEvent
from apps.inventory import catalogue, stock
from apps.inventory.models import Category, Location, Unit
from apps.inventory.tests.factories import main_location, make_item, unit

pytestmark = pytest.mark.django_db


# --- Units ------------------------------------------------------------------------------


def test_an_owner_adds_a_unit_of_their_own(owner_client, business):
    response = owner_client.post(
        reverse("inventory:unit_create"), {"name": "  Tin ", "symbol": "tin", "allows_decimal": ""}
    )
    assert response.url == reverse("inventory:unit_list")
    with scope(business=business):
        tin = Unit.objects.get(name="Tin")
        assert AuditEvent.objects.filter(action="unit.created").count() == 1
    assert (tin.short, tin.allows_decimal) == ("tin", False)


@pytest.mark.parametrize("name", ["kg", "Kilogram", "PIECES", "tin"])
def test_a_unit_name_already_taken_is_refused(business, name):
    catalogue.create_unit(business=business, by=None, name="Tin")
    with pytest.raises(ValidationError) as error:
        catalogue.create_unit(business=business, by=None, name=name)
    assert "name" in error.value.message_dict


def test_the_form_shows_the_refusal_next_to_the_name(owner_client):
    response = owner_client.post(reverse("inventory:unit_create"), {"name": "kg"})
    assert response.status_code == 200
    assert response.context["form"].errors["name"] == ["A unit with this name already exists."]


def test_standard_units_are_read_only_but_can_be_archived(owner_client, business):
    kg = unit(business, "kg")
    response = owner_client.get(reverse("inventory:unit_detail", args=[kg.public_id]))
    assert response.context["form"] is None
    with pytest.raises(ValidationError):
        catalogue.update_unit(unit=kg, by=None, name="Kilo")
    owner_client.post(reverse("inventory:unit_archive", args=[kg.public_id]))
    kg.refresh_from_db()
    assert kg.is_archived


def test_an_archived_unit_stays_on_its_items_but_isnt_offered(business):
    bags = unit(business, "bag")
    item = make_item(business, "Cement", unit_key="bag")
    catalogue.archive_unit(unit=bags, by=None)
    from apps.inventory import items

    items.update_item(item=item, by=None, notes="Keeps its unit")  # still saves
    with pytest.raises(ValidationError) as error:
        make_item(business, "Sand", unit_key="bag")
    assert "unit" in error.value.message_dict


def test_unit_list_puts_standard_units_first(owner_client, business):
    catalogue.create_unit(business=business, by=None, name="Carton")
    response = owner_client.get(reverse("inventory:unit_list"))
    labels = [u.label for u in response.context["current"]]
    assert labels[0] == "Pieces" and labels[-1] == "Carton" and len(labels) == 17


# --- Categories -------------------------------------------------------------------------


@pytest.fixture
def pipes(business):
    return catalogue.create_category(business=business, by=None, name="Pipes")


def test_a_category_can_go_inside_another(business, pipes):
    pvc = catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    assert str(pvc) == "Pipes / PVC"


def test_categories_are_one_level_deep(business, pipes):
    pvc = catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    with pytest.raises(ValidationError) as error:
        catalogue.create_category(business=business, by=None, name="Thin", parent=pvc)
    assert "parent" in error.value.message_dict
    other = catalogue.create_category(business=business, by=None, name="Fittings")
    with pytest.raises(ValidationError):  # Pipes has PVC inside: it stays at the top
        catalogue.update_category(category=pipes, by=None, name="Pipes", parent=other)


def test_a_category_name_is_unique_ignoring_case(business, pipes):
    with pytest.raises(ValidationError):
        catalogue.create_category(business=business, by=None, name="PIPES")


def test_archiving_a_category_with_categories_inside_is_refused(owner_client, business, pipes):
    catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    response = owner_client.post(reverse("inventory:category_archive", args=[pipes.public_id]))
    assert response.url == reverse("inventory:category_detail", args=[pipes.public_id])
    pipes.refresh_from_db()
    assert not pipes.is_archived


def test_a_category_inside_an_archived_one_is_restored_after_it(business, pipes):
    pvc = catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    catalogue.archive_category(category=pvc, by=None)
    catalogue.archive_category(category=pipes, by=None)
    with pytest.raises(ValidationError, match="Restore Pipes first"):
        catalogue.restore_category(category=pvc, by=None)


def test_category_list_shows_children_under_their_parent(owner_client, business, pipes):
    catalogue.create_category(business=business, by=None, name="Cement")
    catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    response = owner_client.get(reverse("inventory:category_list"))
    rows = [(c.name, inside) for c, inside in response.context["rows"]]
    assert rows == [("Cement", False), ("Pipes", False), ("PVC", True)]
    assert "list-rows__child" in response.text


def test_the_form_offers_only_top_categories_of_this_business(business, pipes):
    from apps.businesses.tests.factories import make_business
    from apps.inventory.forms import CategoryForm

    pvc = catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    other = make_business(name="Other")
    catalogue.create_category(business=other, by=None, name="Their category")
    with scope(business=business):  # a request always has one (tenant middleware)
        form = CategoryForm(business=business)
        assert list(form.fields["parent"].queryset) == [pipes]
        assert "parent" not in CategoryForm(business=business, category=pipes).fields
        assert pvc not in form.fields["parent"].queryset


# --- Locations --------------------------------------------------------------------------


def test_an_owner_adds_a_location(owner_client, business):
    response = owner_client.post(
        reverse("inventory:location_create"), {"name": "Godown", "address": "Near the station"}
    )
    assert response.url == reverse("inventory:location_list")
    with scope(business=business):
        assert Location.objects.filter(is_archived=False).count() == 2


def test_the_main_location_cannot_be_archived(business):
    with pytest.raises(ValidationError):
        catalogue.archive_location(location=main_location(business), by=None)


def test_a_location_with_stock_cannot_be_archived(owner_client, business):
    godown = catalogue.create_location(business=business, by=None, name="Godown")
    rice = make_item(business, "Rice", unit_key="kg")
    stock.stock_in(business=business, by=None, item=rice, location=godown, quantity=D(5))
    response = owner_client.post(reverse("inventory:location_archive", args=[godown.public_id]))
    assert response.url == reverse("inventory:location_detail", args=[godown.public_id])
    godown.refresh_from_db()
    assert not godown.is_archived
    stock.stock_out(
        business=business, by=None, item=rice, location=godown, quantity=D(5),
        reason="stock_out_used",
    )  # fmt: skip
    catalogue.archive_location(location=godown, by=None)
    godown.refresh_from_db()
    assert godown.is_archived


# --- The stock rule ---------------------------------------------------------------------


def test_the_owner_turns_on_negative_stock_from_settings(owner_client, business):
    page = owner_client.get(reverse("businesses:settings"))
    assert reverse("inventory:location_list") in page.text
    response = owner_client.post(reverse("inventory:stock_rules"), {"allow_negative_stock": "on"})
    assert response.url == reverse("businesses:settings")
    business.refresh_from_db()
    assert business.allow_negative_stock
    owner_client.post(reverse("inventory:stock_rules"), {})
    business.refresh_from_db()
    assert not business.allow_negative_stock
    with scope(business=business):
        changes = [e.changes for e in AuditEvent.objects.filter(action="business.updated")]
    assert {"allow_negative_stock": [False, True]} in changes


# --- Activity log ------------------------------------------------------------------------


def test_activity_filter_groups_items_units_and_categories(owner_client, business, pipes):
    catalogue.create_unit(business=business, by=None, name="Tin")
    make_item(business, "Cement")
    response = owner_client.get(reverse("businesses:activity"), {"area": "item"})
    actions = {row["event"].action for row in response.context["rows"]}
    assert actions == {"category.created", "unit.created", "item.created"}


def test_no_category_or_unit_of_another_business_leaks_into_lists(owner_client, business):
    from apps.businesses.tests.factories import make_business

    other = make_business(name="Other")
    catalogue.create_category(business=other, by=None, name="Their category")
    response = owner_client.get(reverse("inventory:category_list"))
    assert "Their category" not in response.text
    with scope(business=business):
        assert not Category.objects.filter(name="Their category").exists()
