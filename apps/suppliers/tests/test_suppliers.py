"""Suppliers: rules, pages and who sees what (Phase 4 step 2)."""

from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.models import AuditEvent
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.inventory.tests.factories import make_item
from apps.suppliers import services
from apps.suppliers.models import Registration, Supplier
from apps.suppliers.tests.factories import fake_gstin, make_supplier

pytestmark = pytest.mark.django_db

REGISTERED = Registration.REGISTERED


def _form(**fields):
    data = {
        "name": "Shree Ram Pipes",
        "contact_person": "",
        "phone": "98123 40011",
        "whatsapp": "",
        "email": "",
        "registration": "unregistered",
        "gstin": "",
        "pan": "",
        "state": "",
        "city": "Rajkot",
        "address": "",
        "pin_code": "",
        "payment_days": "",
        "opening_balance": "",
        "notes": "",
    }
    data.update(fields)
    return data


# --- Rules ----------------------------------------------------------------------------------


def test_a_registered_supplier_gets_state_and_pan_from_the_gstin(business):
    gstin = fake_gstin("27")
    supplier = make_supplier(business, registration=REGISTERED, gstin=gstin.lower())
    assert supplier.gstin == gstin
    assert supplier.state == "27"
    assert supplier.pan == gstin[2:12]
    assert supplier.charges_gst


def test_a_registered_supplier_needs_a_gstin(business):
    with pytest.raises(ValidationError) as error:
        make_supplier(business, registration=REGISTERED, gstin="")
    assert "gstin" in error.value.message_dict


def test_a_wrong_gstin_is_refused_with_a_plain_message(business):
    bad = fake_gstin("24")[:-1] + ("A" if fake_gstin("24")[-1] != "A" else "B")
    with pytest.raises(ValidationError) as error:
        make_supplier(business, registration=REGISTERED, gstin=bad)
    assert "typing mistake" in error.value.message_dict["gstin"][0]


def test_an_unregistered_supplier_keeps_no_gstin(business):
    supplier = make_supplier(business, registration="unregistered", gstin=fake_gstin())
    assert supplier.gstin == ""
    assert not supplier.charges_gst


def test_composition_suppliers_charge_no_gst(business):
    supplier = make_supplier(business, registration="composition", gstin=fake_gstin())
    assert not supplier.charges_gst


def test_a_pan_that_does_not_match_the_gstin_is_refused(business):
    with pytest.raises(ValidationError) as error:
        make_supplier(business, registration=REGISTERED, gstin=fake_gstin(), pan="ABCDE1234F")
    assert "pan" in error.value.message_dict


def test_a_different_state_is_saved_with_a_warning(business):
    supplier = make_supplier(business, registration=REGISTERED, gstin=fake_gstin("24"), state="27")
    assert supplier.state == "27"
    assert supplier.state_mismatch


@pytest.mark.parametrize("name", ["patel hardware", " Patel   Hardware "])
def test_names_are_unique_ignoring_case_and_spaces(business, name):
    make_supplier(business)
    with pytest.raises(ValidationError) as error:
        make_supplier(business, name=name)
    assert error.value.message_dict["name"] == ["A supplier with this name already exists."]


def test_the_same_name_is_fine_in_another_business(business):
    make_supplier(business)
    make_supplier(make_business(name="Other"))


def test_an_archived_supplier_name_says_restore(business):
    supplier = make_supplier(business)
    services.archive_supplier(supplier=supplier, by=None)
    with pytest.raises(ValidationError) as error:
        make_supplier(business)
    assert "Restore" in error.value.message_dict["name"][0]


def test_changes_are_logged_with_plain_labels(business):
    supplier = make_supplier(business, opening_balance=D("0"))
    services.update_supplier(
        supplier=supplier, by=None, name="Patel Hardware Co", opening_balance=D("1500")
    )
    with scope(business=business):
        event = AuditEvent.objects.get(action="supplier.updated")
    lines = audit.change_lines(event)
    assert "Supplier name: Patel Hardware → Patel Hardware Co" in lines
    assert "Amount owed at the start: ₹0.00 → ₹1,500.00" in lines


def test_nothing_changed_logs_nothing(business):
    supplier = make_supplier(business)
    services.update_supplier(supplier=supplier, by=None, name="Patel Hardware")
    with scope(business=business):
        assert not AuditEvent.objects.filter(action="supplier.updated").exists()


def test_search_text_covers_name_city_phone_and_gstin(business):
    gstin = fake_gstin()
    supplier = make_supplier(
        business, city="Rajkot", phone="+919812340011", registration=REGISTERED, gstin=gstin
    )
    for word in ("patel", "rajkot", "9812340011", gstin.lower()):
        assert word in supplier.search_text


# --- Pages ------------------------------------------------------------------------------------


def test_the_owner_adds_a_supplier(owner_client, business):
    page = owner_client.get(reverse("suppliers:supplier_create"))
    key = page.context["form"].initial["form_key"]
    response = owner_client.post(
        reverse("suppliers:supplier_create"),
        _form(form_key=key, opening_balance="1,250.50"),
    )
    with scope(business=business):
        supplier = Supplier.objects.for_business(business).get()
    assert response.url == reverse("suppliers:supplier_detail", args=[supplier.public_id])
    assert supplier.opening_balance == D("1250.50")
    assert str(supplier.phone) == "+919812340011"
    # The same form sent again (a double tap) adds nothing.
    again = owner_client.post(reverse("suppliers:supplier_create"), _form(form_key=key))
    assert again.url == reverse("suppliers:supplier_list")
    with scope(business=business):
        assert Supplier.objects.for_business(business).count() == 1


def test_form_errors_are_shown_next_to_the_box(owner_client, business):
    page = owner_client.get(reverse("suppliers:supplier_create"))
    key = page.context["form"].initial["form_key"]
    response = owner_client.post(
        reverse("suppliers:supplier_create"),
        _form(form_key=key, registration="registered", gstin="", phone="12"),
    )
    assert response.status_code == 200
    assert "Enter the GSTIN, or choose Not GST registered" in response.text
    assert "Enter a phone number, like 98765 43210" in response.text


def test_the_state_warning_shows_after_saving_and_on_the_page(owner_client, business):
    supplier = make_supplier(business)
    response = owner_client.post(
        reverse("suppliers:supplier_edit", args=[supplier.public_id]),
        _form(name="Patel Hardware", registration="registered", gstin=fake_gstin("24"), state="27"),
        follow=True,
    )
    assert "The GSTIN is from Gujarat, but the state chosen is Maharashtra" in response.text


def test_the_list_searches_and_shows_dues_only_with_payments_view(client, business):
    make_supplier(business, city="Rajkot", opening_balance=D("2500"))
    make_supplier(business, name="Mehta Steel", city="Surat")
    manager = make_member(business, SystemRole.MANAGER).user  # has payments.view
    client.force_login(manager)
    page = client.get(reverse("suppliers:supplier_list"), {"q": "rajk"})
    assert "Patel Hardware" in page.text and "Mehta Steel" not in page.text
    assert "₹2,500.00" in page.text


def test_staff_cannot_see_suppliers(client, business):
    client.force_login(make_member(business, SystemRole.STAFF).user)
    assert client.get(reverse("suppliers:supplier_list")).status_code == 403


def test_the_detail_page_has_call_and_whatsapp_buttons(owner_client, business):
    supplier = make_supplier(business, phone="+919812340011", whatsapp="+919812340022")
    page = owner_client.get(reverse("suppliers:supplier_detail", args=[supplier.public_id]))
    assert 'href="tel:+919812340011"' in page.text
    assert 'href="https://wa.me/919812340022"' in page.text


def test_archive_and_restore(owner_client, business):
    supplier = make_supplier(business)
    owner_client.post(reverse("suppliers:supplier_archive", args=[supplier.public_id]), follow=True)
    assert "Patel Hardware" not in owner_client.get(reverse("suppliers:supplier_list")).text
    archived = owner_client.get(reverse("suppliers:supplier_list"), {"show": "archived"})
    assert "Patel Hardware" in archived.text
    owner_client.post(reverse("suppliers:supplier_restore", args=[supplier.public_id]))
    supplier.refresh_from_db()
    assert not supplier.is_archived


def test_more_page_links_to_suppliers(owner_client):
    assert reverse("suppliers:supplier_list") in owner_client.get(reverse("core:more")).text


# --- An item's usual supplier ---------------------------------------------------------------


def test_an_item_remembers_its_usual_supplier(owner_client, business):
    supplier = make_supplier(business)
    item = make_item(business, "Cement")
    page = owner_client.get(reverse("inventory:item_edit", args=[item.public_id]))
    assert "Usual supplier" in page.text
    form = page.context["form"]
    data = {}
    for name in form.fields:  # the form as it was shown, then the usual supplier chosen
        value = form.initial.get(name)
        data[name] = "" if value is None else getattr(value, "public_id", value)
    data["preferred_supplier"] = str(supplier.public_id)
    owner_client.post(reverse("inventory:item_edit", args=[item.public_id]), data)
    item.refresh_from_db()
    assert item.preferred_supplier == supplier
    detail = owner_client.get(reverse("inventory:item_detail", args=[item.public_id]))
    assert reverse("suppliers:supplier_detail", args=[supplier.public_id]) in detail.text


def test_a_supplier_from_another_business_is_refused(business):
    other = make_supplier(make_business(name="Other"))
    item = make_item(business, "Cement")
    from apps.inventory import items

    with pytest.raises(ValidationError):
        items.update_item(item=item, by=None, preferred_supplier=other)


def test_without_suppliers_view_the_item_form_has_no_supplier_box(client, business):
    item = make_item(business, "Cement")
    from apps.accounts.tests.factories import UserFactory
    from apps.businesses import roles
    from apps.businesses import services as business_services

    role = roles.create_role(
        business=business, name="Items only", permissions=["items.view", "items.manage"], by=None
    )
    user = UserFactory()
    business_services.add_member(business=business, user=user, role=role)
    client.force_login(user)
    page = client.get(reverse("inventory:item_edit", args=[item.public_id]))
    assert "Usual supplier" not in page.text
