"""The "Purchase orders" part of Settings (brief 8.9) and a location's state."""

from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django_scopes import scope

from apps.businesses import audit, services
from apps.businesses.models import AuditEvent
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_member
from apps.inventory import catalogue
from apps.inventory.models import Location
from apps.inventory.tests.factories import main_location

pytestmark = pytest.mark.django_db

GOOD = {
    "po_prefix": " sg-po ",
    "grn_prefix": "GRN",
    "po_approval_limit": "50,000",
    "allow_over_receiving": "on",
    "round_off_totals": "on",
    "po_terms": "Delivery within 7 days.",
}


def test_new_businesses_get_sensible_defaults(business):
    assert (business.po_prefix, business.grn_prefix) == ("PO", "GRN")
    assert business.po_approval_limit is None  # no order needs approval
    assert not business.allow_over_receiving
    assert business.round_off_totals


def test_the_owner_saves_the_purchase_order_settings(owner_client, business):
    page = owner_client.get(reverse("businesses:settings"))
    assert reverse("businesses:purchase_settings") in page.text
    response = owner_client.post(reverse("businesses:purchase_settings"), GOOD)
    assert response.url == reverse("businesses:settings") + "#purchase-h"
    business.refresh_from_db()
    assert business.po_prefix == "SG-PO"
    assert business.po_approval_limit == D("50000.00")
    assert business.allow_over_receiving
    assert business.po_terms == "Delivery within 7 days."
    with scope(business=business):
        event = AuditEvent.objects.get(action="business.updated")
    assert event.changes["po_approval_limit"] == [None, "50000.00"]
    assert any("Start of purchase order numbers" in line for line in audit.change_lines(event))


def test_an_empty_limit_means_no_approval(owner_client, business):
    owner_client.post(reverse("businesses:purchase_settings"), GOOD)
    owner_client.post(reverse("businesses:purchase_settings"), {**GOOD, "po_approval_limit": ""})
    business.refresh_from_db()
    assert business.po_approval_limit is None


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("po_prefix", "PO/26", "Use up to 10 letters, digits or dashes"),
        ("po_prefix", "", "Enter the start of the number"),
        ("po_approval_limit", "-5", "Enter 0 or more"),
        ("po_approval_limit", "abc", "Enter a number"),
    ],
)
def test_bad_values_are_shown_next_to_the_field(owner_client, business, field, value, message):
    response = owner_client.post(reverse("businesses:purchase_settings"), {**GOOD, field: value})
    assert response.status_code == 400
    assert message in response.text
    business.refresh_from_db()
    assert business.po_prefix == "PO"


def test_only_someone_with_settings_permission_can_change_them(client, business):
    manager = make_member(business, SystemRole.MANAGER).user
    client.force_login(manager)
    assert client.post(reverse("businesses:purchase_settings"), GOOD).status_code == 403


def test_the_service_refuses_other_fields(business):
    with pytest.raises(ValueError):
        services.set_purchase_rules(business=business, by=None, name="Other")


def test_the_service_checks_the_prefix(business):
    with pytest.raises(ValidationError):
        services.set_purchase_rules(business=business, by=None, po_prefix="PO 1")


def test_nothing_changed_writes_no_activity(business):
    services.set_purchase_rules(business=business, by=None, po_prefix="PO")
    with scope(business=business):
        assert not AuditEvent.objects.filter(action="business.updated").exists()


# --- A location's state -------------------------------------------------------------------


def test_a_location_delivers_to_the_business_state_unless_it_has_its_own(business):
    business.state = "24"
    business.save()
    with scope(business=business):
        assert main_location(business).delivery_state == "24"
    godown = catalogue.create_location(business=business, by=None, name="Godown", state="27")
    assert godown.delivery_state == "27"


def test_the_location_form_saves_the_state(owner_client, business):
    owner_client.post(
        reverse("inventory:location_create"),
        {"name": "Mumbai godown", "address": "", "state": "27"},
    )
    with scope(business=business):
        godown = Location.objects.for_business(business).get(name="Mumbai godown")
    assert godown.state == "27"
    page = owner_client.get(reverse("inventory:location_detail", args=[godown.public_id]))
    assert "Same as the business" in page.text
