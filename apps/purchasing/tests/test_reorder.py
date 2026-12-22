"""Reordering what is low (Phase 4 step 9), Home's purchase figures, and ordering from an
item's page."""

import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse
from django_scopes import scope

from apps.businesses import services
from apps.businesses.idempotency import AlreadySaved
from apps.businesses.numbering import business_today
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.inventory import items, stock
from apps.inventory.tests.factories import main_location, make_item
from apps.purchasing import orders, reorder
from apps.purchasing.models import OrderStatus, PurchaseOrder
from apps.purchasing.reorder import Choice
from apps.purchasing.tests.factories import gst_business, gst_supplier, line, make_order, rate
from apps.suppliers import services as supplier_services

pytestmark = pytest.mark.django_db

PAGE = reverse("purchasing:reorder")
HOME = reverse("core:home")
LIST = reverse("purchasing:order_list")
NEW = reverse("purchasing:order_create")


@pytest.fixture
def shop():
    return gst_business()


def signed_in(shop, role) -> Client:
    client = Client()
    client.force_login(make_member(shop, role).user)
    return client


@pytest.fixture
def owner(shop):
    return signed_in(shop, SystemRole.OWNER)


@pytest.fixture
def mehta(shop):
    return gst_supplier(shop, name="Mehta Steel")


def low(shop, name, *, have="0", unit="bag", **fields):
    """An item with `have` in stock."""
    item = make_item(shop, name, unit_key=unit, gst_rate=rate(18), **fields)
    if D(have):
        stock.opening_stock(
            business=shop, by=None, item=item, location=main_location(shop), quantity=D(have)
        )
    return item


def found(shop) -> dict:
    return {each.item.name: each for each in reorder.candidates(shop)}


def sent(shop, supplier, *lines, **fields):
    order = make_order(shop, supplier, list(lines), **fields)
    return orders.mark_sent(order=order, by=None, can_approve=True)


def page(client, address, **query) -> str:
    response = client.get(address, query)
    assert response.status_code == 200
    return response.content.decode()


# --- What to order ---------------------------------------------------------------------------


def test_only_low_items_the_emptiest_first(shop, mehta):
    low(shop, "Cement", have="30", reorder_level=D(100), preferred_supplier=mehta)
    low(shop, "Putty", have="500", reorder_level=D(100))
    low(shop, "Tape")
    items.archive_item(item=low(shop, "Old tile"), by=None)
    names = [each.item.name for each in reorder.candidates(shop)]
    assert names == ["Tape", "Cement"]
    assert found(shop)["Cement"].supplier == mehta
    supplier_services.archive_supplier(supplier=mehta, by=None)
    assert found(shop)["Cement"].supplier is None


def test_the_suggested_quantity(shop, mehta):
    usual = low(shop, "Usual", have="30", reorder_level=D(100), reorder_quantity=D(150))
    to_level = low(shop, "To level", have="30", reorder_level=D(100))
    low(shop, "No level")
    low(shop, "Wire", unit="kg", have="2.5", reorder_level=D("5"))
    each = found(shop)
    assert each["Usual"].suggested == 150
    assert each["To level"].suggested == 170  # back to twice the level
    assert each["No level"].suggested is None
    assert each["Wire"].suggested == D("7.5")

    sent(shop, mehta, line(to_level, "50", "10"), line(usual, "10", "10"))
    each = found(shop)
    assert (each["To level"].on_order, each["To level"].suggested) == (50, 120)
    assert not each["To level"].enough_coming  # 30 + 50 is still below 100
    make_order(shop, mehta, [line(usual, "70", "10")])  # a draft counts too
    each = found(shop)
    assert each["Usual"].on_order == 80
    assert each["Usual"].enough_coming


def test_one_draft_for_each_supplier(shop, mehta):
    rana = gst_supplier(shop, name="Rana Cement")
    cement = low(shop, "Cement", purchase_price=D("372"))
    pipe, tape = low(shop, "Pipe", unit="pcs"), low(shop, "Tape", unit="roll")
    sent(shop, rana, line(cement, "1", "365"))
    choices = [Choice(cement, D(100), rana), Choice(pipe, D(5), mehta), Choice(tape, D(9), rana)]
    key = uuid.uuid4()
    made = reorder.create_drafts(business=shop, by=None, choices=choices, key=key)
    assert [order.supplier.name for order in made] == ["Rana Cement", "Mehta Steel"]
    assert {order.status for order in made} == {OrderStatus.DRAFT}
    with scope(business=shop):
        lines = [(each.item.name, each.quantity, each.rate) for each in made[0].lines.all()]
    assert lines == [("Cement", D(100), D("365.00")), ("Tape", D(9), D("0.00"))]
    with pytest.raises(AlreadySaved):
        reorder.create_drafts(business=shop, by=None, choices=choices, key=key)
    with pytest.raises(ValidationError, match="Tick at least one"):
        reorder.create_drafts(business=shop, by=None, choices=[])


def test_nothing_is_made_if_one_order_fails(shop, mehta):
    theirs = gst_supplier(make_business(name="Other"), name="Theirs")
    cement = low(shop, "Cement")
    with pytest.raises(ValidationError):
        reorder.create_drafts(
            business=shop,
            by=None,
            choices=[Choice(cement, D(1), mehta), Choice(cement, D(1), theirs)],
        )
    with scope(business=shop):
        assert not PurchaseOrder.objects.for_business(shop).exists()


# --- The page --------------------------------------------------------------------------------


def boxes(item, quantity, supplier=None, *, pick=True) -> dict:
    prefix = f"l-{item.public_id.hex}"
    data = {f"{prefix}-quantity": quantity}
    if pick:
        data[f"{prefix}-pick"] = "on"
    if supplier is not None:
        data[f"{prefix}-supplier"] = str(supplier.public_id)
    return data


def test_tick_check_and_get_drafts(owner, shop, mehta):
    rana = gst_supplier(shop, name="Rana Cement")
    cement = low(shop, "Cement", have="30", reorder_level=D(1000), preferred_supplier=mehta)
    tape = low(shop, "Tape", unit="roll")
    text = page(owner, PAGE)
    assert 'value="1970"' in text  # no comma in the box
    assert text.count(" checked") == 1  # the tape has no supplier or quantity yet

    key = {"form_key": str(uuid.uuid4())}
    wrong = {**key, **boxes(cement, "1.5"), **boxes(tape, "")}
    text = owner.post(PAGE, wrong).content.decode()
    assert "are counted in whole numbers" in text
    assert "Enter the quantity" in text and "Choose a supplier" in text
    text = owner.post(PAGE, {**key, **boxes(cement, "x", pick=False)}).content.decode()
    assert "Tick at least one item." in text

    data = {**key, **boxes(cement, "100"), **boxes(tape, "20", rana)}
    response = owner.post(PAGE, data, follow=True)
    text = response.content.decode()
    assert "2 draft orders are made. Check each one, then send it." in text
    assert "Mehta Steel" in text and "Rana Cement" in text
    response = owner.post(PAGE, data, follow=True)
    assert "These orders were already made." in response.content.decode()
    assert "100 bag already on order" in page(owner, PAGE)


def test_one_draft_opens_and_points_out_missing_rates(owner, shop, mehta):
    tape = low(shop, "Tape", unit="roll", preferred_supplier=mehta)
    data = {"form_key": str(uuid.uuid4()), **boxes(tape, "20")}
    text = owner.post(PAGE, data, follow=True).content.decode()
    assert "1 draft order is made. Check it, then send it." in text
    assert "1 item has a rate of ₹0." in text


def test_another_businesss_supplier_is_refused(owner, shop, mehta):
    theirs = gst_supplier(make_business(name="Other"), name="Theirs")
    tape = low(shop, "Tape", unit="roll")
    data = {"form_key": str(uuid.uuid4()), **boxes(tape, "20", theirs)}
    assert "Choose a supplier from the list" in owner.post(PAGE, data).content.decode()


def test_empty_pages_say_what_to_do(owner, shop):
    assert "No items are low on stock" in page(owner, PAGE)
    low(shop, "Tape")
    assert "Add a supplier first" in page(owner, PAGE)


# --- Home, the items list and an item's page ---------------------------------------------------


def test_home_shows_what_needs_attention(owner, shop, mehta):
    cement = low(shop, "Cement")
    text = page(owner, HOME)
    assert PAGE in text and "waiting for your approval" not in text and "due today" not in text
    today = business_today(shop)
    for days in (0, -3, 4):
        order = sent(shop, mehta, line(cement, "1", "10"))
        with scope(business=shop):
            PurchaseOrder.objects.filter(pk=order.pk).update(
                expected_date=today + timedelta(days=days)
            )
    services.set_purchase_rules(business=shop, by=None, po_approval_limit=D(1))
    shop.refresh_from_db()
    waiting = make_order(shop, mehta, [line(cement, "1", "10")])
    orders.submit_for_approval(order=waiting, by=None)

    text = page(owner, HOME)
    assert "1 order is waiting for your approval" in text
    assert "2 deliveries are due today or late" in text
    assert "2 orders" in page(owner, LIST, show="due")
    staff = signed_in(shop, SystemRole.STAFF)
    text = page(staff, HOME)
    assert "2 deliveries are due today or late" in text
    assert "waiting for your approval" not in text and PAGE not in text
    accountant = signed_in(shop, SystemRole.ACCOUNTANT)
    assert f'href="{LIST}?show=due"' in page(accountant, HOME)


def test_the_low_stock_list_leads_to_the_page(owner, shop):
    low(shop, "Tape")
    items_page = reverse("inventory:item_list")
    assert PAGE in page(owner, items_page, stock="low")
    assert PAGE not in page(owner, items_page)
    assert PAGE not in page(signed_in(shop, SystemRole.STAFF), items_page, stock="low")


def test_create_an_order_from_an_item(owner, shop, mehta):
    cement = low(shop, "Cement", preferred_supplier=mehta)
    tape = low(shop, "Tape", unit="roll")
    detail = reverse("inventory:item_detail", args=[cement.public_id])
    link = f"{NEW}?item={cement.public_id}&amp;supplier={mehta.public_id}"
    assert link in page(owner, detail)
    text = page(owner, NEW, item=cement.public_id, supplier=mehta.public_id)
    assert "Quantity (bag)" in text
    # Without a usual supplier, the item is kept while one is chosen.
    text = page(owner, NEW, item=tape.public_id)
    assert f"?supplier={mehta.public_id}&amp;item={tape.public_id}" in text

    order = sent(shop, mehta, line(cement, "40", "372"))
    text = page(owner, detail)
    assert "On order" in text and order.number in text and "40 bag" in text
    assert order.number not in page(signed_in(shop, SystemRole.STAFF), detail)
