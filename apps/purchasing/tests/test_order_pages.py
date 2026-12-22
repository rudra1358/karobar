"""Purchase order pages: the list, the form (with and without JavaScript), the order's
page and its actions, and who may do what (Phase 4 step 4)."""

import re
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django_scopes import scope

from apps.accounts.tests.factories import UserFactory
from apps.businesses import roles, services
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.inventory.tests.factories import main_location, make_item
from apps.purchasing import orders
from apps.purchasing.models import OrderStatus, PurchaseOrder
from apps.purchasing.tests.factories import gst_business, gst_supplier, line, make_order, rate

pytestmark = pytest.mark.django_db

NEW = reverse("purchasing:order_create")
LIST = reverse("purchasing:order_list")
TOTALS = reverse("purchasing:order_totals")
ITEMS = reverse("purchasing:order_items")


@pytest.fixture
def shop():
    return gst_business()


@pytest.fixture
def boss(shop):
    return make_member(shop, SystemRole.OWNER).user


@pytest.fixture
def boss_client(client, boss):
    client.force_login(boss)
    return client


@pytest.fixture
def supplier(shop):
    return gst_supplier(shop)


@pytest.fixture
def cement(shop):
    return make_item(
        shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18), purchase_price=D("370")
    )


def _url(name, order):
    return reverse(f"purchasing:{name}", args=[order.public_id])


def _form_data(response) -> dict:
    """Every box of the order form as the page filled it in, like a browser sends it."""
    form = response.context["form"]
    data = {"supplier": str(form["supplier"].value())}
    for name in ("deliver_to", "expected_date", "notes", "terms", "language", "form_key"):
        if name in form.fields:
            value = form[name].value()
            data[name] = "" if value is None else str(value)
    keys = []
    for row in response.context["rows"]:
        keys.append(row.key)
        for name in row.form.fields:
            value = row.form[name].value()
            data[f"{row.prefix}-{name}"] = "" if value is None else str(value)
    data["row"] = keys
    return data


def _new_form(client, supplier, item=None):
    query = f"?supplier={supplier.public_id}" + (f"&item={item.public_id}" if item else "")
    return client.get(NEW + query)


# --- Making an order ------------------------------------------------------------------------


def test_new_order_starts_by_choosing_the_supplier(boss_client, supplier):
    page = boss_client.get(NEW)
    assert page.status_code == 200
    assert "Who are you buying from?" in page.text
    assert supplier.name in page.text
    found = boss_client.get(NEW, {"q": "mehta"}, headers={"HX-Request": "true"})
    assert 'id="pick-results"' in found.text and "Mehta Steel" in found.text
    assert "<html" not in found.text


def test_no_suppliers_means_add_one_first(boss_client):
    page = boss_client.get(NEW)
    assert "Add a supplier first" in page.text


def test_save_a_draft_then_send_it(boss_client, shop, supplier, cement):
    page = _new_form(boss_client, supplier, cement)
    assert page.status_code == 200
    data = _form_data(page)
    row = page.context["rows"][0]
    assert data[f"{row.prefix}-rate"] == "370.00"  # the usual purchase price
    data[f"{row.prefix}-quantity"] = "10"
    data["action"] = "save"
    response = boss_client.post(NEW + f"?supplier={supplier.public_id}", data)
    with scope(business=shop):
        order = PurchaseOrder.objects.for_business(shop).get()
    assert response.status_code == 302 and response.url == _url("order_detail", order)
    assert (order.status, order.number, order.grand_total) == ("draft", "", D("4366.00"))

    detail = boss_client.get(_url("order_detail", order))
    assert "Draft order" in detail.text and "Mark as sent" in detail.text
    sent = boss_client.post(_url("order_send", order), follow=True)
    order.refresh_from_db()
    assert order.status == OrderStatus.SENT and order.number.startswith("PO/")
    assert f"{order.number} is marked as sent." in sent.text


def test_send_straight_from_the_form(boss_client, shop, supplier, cement):
    page = _new_form(boss_client, supplier, cement)
    data = _form_data(page)
    data[f"{page.context['rows'][0].prefix}-quantity"] = "2"
    data["action"] = "send"
    boss_client.post(NEW, data)
    with scope(business=shop):
        order = PurchaseOrder.objects.for_business(shop).get()
    assert order.status == OrderStatus.SENT


def test_a_double_tap_saves_one_order(boss_client, shop, supplier, cement):
    page = _new_form(boss_client, supplier, cement)
    data = _form_data(page)
    data[f"{page.context['rows'][0].prefix}-quantity"] = "2"
    data["action"] = "save"
    boss_client.post(NEW, data)
    again = boss_client.post(NEW, data, follow=True)
    assert "This order was already saved." in again.text
    with scope(business=shop):
        assert PurchaseOrder.objects.for_business(shop).count() == 1


def test_mistakes_are_listed_by_line_and_kept(boss_client, shop, supplier, cement):
    page = _new_form(boss_client, supplier, cement)
    data = _form_data(page)
    prefix = page.context["rows"][0].prefix
    data.update({f"{prefix}-quantity": "", f"{prefix}-rate": "abc", "action": "save"})
    response = boss_client.post(NEW, data)
    assert response.status_code == 200
    assert "Line 1: Enter the quantity" in response.text
    assert "Line 1: Enter a number, like 12 or 12.5" in response.text
    assert f'href="#id_{prefix}-quantity"' in response.text
    with scope(business=shop):
        assert not PurchaseOrder.objects.for_business(shop).exists()


def test_whole_units_and_old_gst_rates_are_refused_by_line(boss_client, supplier, cement):
    page = _new_form(boss_client, supplier, cement)
    data = _form_data(page)
    prefix = page.context["rows"][0].prefix
    data.update({f"{prefix}-quantity": "2.5", "action": "save"})
    response = boss_client.post(NEW, data)
    assert "Line 1: Bags are counted in whole numbers" in response.text or (
        "counted in whole numbers" in response.text
    )
    data.update({f"{prefix}-quantity": "2", f"{prefix}-gst": "12"})
    response = boss_client.post(NEW, data)
    assert "Line 1: Choose a GST rate from the list" in response.text


def test_an_order_needs_a_line(boss_client, supplier):
    page = _new_form(boss_client, supplier)
    data = _form_data(page)
    data["action"] = "save"
    response = boss_client.post(NEW, data)
    assert "Add at least one item to the order." in response.text


def test_without_javascript_find_add_and_remove_are_buttons(boss_client, supplier, cement):
    page = _new_form(boss_client, supplier)
    data = _form_data(page)
    found = boss_client.post(NEW, {**data, "q": "cem", "find": "1"})
    assert [item.name for item in found.context["results"]] == ["Cement OPC 53"]
    added = boss_client.post(NEW, {**data, "add_item": str(cement.public_id)})
    assert [row.item for row in added.context["rows"]] == [cement]
    data = _form_data(added)
    removed = boss_client.post(NEW, {**data, "remove": added.context["rows"][0].key})
    assert removed.context["rows"] == []
    refreshed = boss_client.post(NEW, {**data, "refresh": "1"})  # Enter in a box
    assert len(refreshed.context["rows"]) == 1
    with scope(business=supplier.business):
        assert not PurchaseOrder.objects.for_business(supplier.business).exists()


def test_another_business_item_is_refused(boss_client, supplier, cement):
    other_item = make_item(make_business(name="Other"), "Sand")
    page = _new_form(boss_client, supplier, cement)
    data = _form_data(page)
    prefix = page.context["rows"][0].prefix
    data.update({f"{prefix}-item": str(other_item.public_id), f"{prefix}-quantity": "1"})
    data["action"] = "save"
    response = boss_client.post(NEW, data)
    assert "Line 1: Choose an item from the list" in response.text
    other_supplier = gst_supplier(make_business(name="Third"), name="Elsewhere")
    assert boss_client.get(NEW + f"?supplier={other_supplier.public_id}").status_code == 404


# --- Live totals and the item search (htmx) ---------------------------------------------


def test_live_totals_follow_the_boxes(boss_client, supplier, cement):
    page = _new_form(boss_client, supplier, cement)
    data = _form_data(page)
    prefix = page.context["rows"][0].prefix
    data[f"{prefix}-quantity"] = "10"
    response = boss_client.post(TOTALS, data, headers={"HX-Request": "true"})
    assert response.status_code == 200
    text = response.text
    assert 'id="order-check"' in text
    assert "₹3,700.00" in text and "₹333.00" in text  # taxable, CGST
    assert re.search(rf'id="{prefix}-result" hx-swap-oob="true"', text)
    assert 'id="order-total" class="sticky-bar__amount" hx-swap-oob="true">₹4,366.00' in text
    assert "same state as the delivery" in text


def test_live_totals_say_when_approval_is_needed(client, shop, supplier, cement):
    services.set_purchase_rules(business=shop, by=None, po_approval_limit=D("1000"))
    clerk = roles.create_role(
        business=shop,
        name="Buyer",
        permissions=["purchasing.po.view", "purchasing.po.manage", "items.view"],
        by=None,
    )
    member = services.add_member(business=shop, user=UserFactory(), role=clerk)
    client.force_login(member.user)
    page = _new_form(client, supplier, cement)
    data = _form_data(page)
    data[f"{page.context['rows'][0].prefix}-quantity"] = "10"
    response = client.post(TOTALS, data)
    assert "Send for approval" in response.text


def test_item_search_and_new_line_blocks(boss_client, supplier, cement):
    found = boss_client.get(ITEMS, {"q": "ceme"})
    assert 'id="item-results"' in found.text and "Cement OPC 53" in found.text
    assert boss_client.get(ITEMS, {"q": "c"}).context["results"] == []
    block = boss_client.get(ITEMS, {"item": str(cement.public_id)})
    assert "data-order-line" in block.text and 'name="row"' in block.text
    assert "Quantity (bag)" in block.text and "Last rate ₹370.00" in block.text
    other = make_item(make_business(name="Other"), "Sand")
    assert "data-order-line" not in boss_client.get(ITEMS, {"item": str(other.public_id)}).text


# --- Changing an order --------------------------------------------------------------------


def test_changing_a_draft(boss_client, shop, supplier, cement):
    order = make_order(shop, supplier, [line(cement, "10", "372")])
    page = boss_client.get(_url("order_edit", order))
    assert page.status_code == 200 and "reason" not in page.context["form"].fields
    data = _form_data(page)
    data[f"{page.context['rows'][0].prefix}-quantity"] = "20"
    data["action"] = "save"
    response = boss_client.post(_url("order_edit", order), data)
    assert response.status_code == 302
    order.refresh_from_db()
    assert order.taxable == D("7440.00")


def test_changing_a_sent_order_makes_a_revision(boss_client, shop, supplier, cement):
    order = make_order(shop, supplier, [line(cement, "10", "372")])
    orders.mark_sent(order=order, by=None, can_approve=True)
    page = boss_client.get(_url("order_edit", order))
    assert "Saving makes revision 1" in page.text
    assert "Change<span" not in page.text  # the supplier can't change any more
    data = _form_data(page)
    data.update({f"{page.context['rows'][0].prefix}-rate": "365", "reason": "New rate"})
    data["action"] = "save"
    response = boss_client.post(_url("order_edit", order), data, follow=True)
    order.refresh_from_db()
    assert order.revision == 1
    assert f"{order.number} is changed. It is now revision 1." in response.text
    assert "Earlier versions" in response.text and "New rate" in response.text


def test_choosing_another_supplier_for_a_draft(boss_client, shop, supplier, cement):
    order = make_order(shop, supplier, [line(cement, "1", "1")])
    picker = boss_client.get(_url("order_edit", order) + "?pick=1")
    assert "Choose another supplier" in picker.text
    other = gst_supplier(shop, name="Patel Traders", state="27")
    page = boss_client.get(_url("order_edit", order) + f"?supplier={other.public_id}")
    data = _form_data(page)
    data["action"] = "save"
    boss_client.post(_url("order_edit", order), data)
    order.refresh_from_db()
    assert order.supplier == other and order.tax_mode == "igst"


def test_a_finished_order_cannot_be_changed(boss_client, shop, supplier, cement):
    order = make_order(shop, supplier, [line(cement, "1", "1")])
    orders.mark_sent(order=order, by=None, can_approve=True)
    orders.cancel(order=order, by=None, reason="Not needed")
    response = boss_client.get(_url("order_edit", order), follow=True)
    assert "This order is finished and can&#x27;t be changed." in response.text


# --- Approval, send back, cancel, close, delete ---------------------------------------------


@pytest.fixture
def waiting(shop, supplier, cement):
    services.set_purchase_rules(business=shop, by=None, po_approval_limit=D("1000"))
    shop.refresh_from_db()
    order = make_order(shop, supplier, [line(cement, "10", "372")])
    return orders.submit_for_approval(order=order, by=None)


def test_the_approver_sees_and_approves_waiting_orders(boss_client, waiting):
    listing = boss_client.get(LIST)
    assert "1 order is waiting for your approval" in listing.text
    tab = boss_client.get(LIST, {"show": "approval"})
    assert list(tab.context["page"]) == [waiting]
    page = boss_client.get(_url("order_detail", waiting))
    assert "This order needs your approval" in page.text
    boss_client.post(_url("order_approve", waiting))
    waiting.refresh_from_db()
    assert waiting.status == OrderStatus.APPROVED
    again = boss_client.post(_url("order_approve", waiting), follow=True)
    assert "This order isn&#x27;t waiting for approval any more." in again.text


def test_send_back_needs_a_note(boss_client, waiting):
    url = _url("order_send_back", waiting)
    assert "What needs to change?" in boss_client.get(url).text
    response = boss_client.post(url, {"reason": ""})
    assert "Say what needs to change" in response.text
    boss_client.post(url, {"reason": "Ask for a better rate"})
    waiting.refresh_from_db()
    assert (waiting.status, waiting.status_reason) == ("draft", "Ask for a better rate")
    page = boss_client.get(_url("order_detail", waiting))
    assert "Sent back:" in page.text and "Ask for a better rate" in page.text


def test_someone_without_approval_waits(client, shop, waiting):
    member = make_member(shop, SystemRole.ACCOUNTANT)
    client.force_login(member.user)
    page = client.get(_url("order_detail", waiting))
    assert "Waiting for someone who can approve orders" in page.text
    assert "Approve order" not in page.text
    assert client.post(_url("order_approve", waiting)).status_code == 403


def test_cancel_and_close_short(boss_client, shop, supplier, cement):
    order = make_order(shop, supplier, [line(cement, "10", "372")])
    orders.mark_sent(order=order, by=None, can_approve=True)
    page = boss_client.get(_url("order_detail", order))
    assert "Cancel order" in page.text and "Close order short" not in page.text
    response = boss_client.post(
        _url("order_cancel", order), {"reason": "Supplier out of stock"}, follow=True
    )
    order.refresh_from_db()
    assert order.status == OrderStatus.CANCELLED
    assert f"{order.number} is cancelled." in response.text
    assert "Why it was cancelled:" in response.text

    partly = make_order(shop, supplier, [line(cement, "10", "372")])
    orders.mark_sent(order=partly, by=None, can_approve=True)
    with scope(business=shop):
        partly.lines.update(received=D("4"))
        PurchaseOrder.objects.filter(pk=partly.pk).update(status=OrderStatus.PARTLY_RECEIVED)
    page = boss_client.get(_url("order_detail", partly))
    assert "Close order short" in page.text and "Cancel order" not in page.text
    boss_client.post(_url("order_close", partly), {"reason": "Rest not coming"})
    partly.refresh_from_db()
    assert partly.status == OrderStatus.CLOSED


def test_delete_a_draft(boss_client, shop, supplier, cement):
    order = make_order(shop, supplier, [line(cement, "1", "1")])
    response = boss_client.post(_url("order_delete", order), follow=True)
    assert "The draft order is deleted." in response.text
    with scope(business=shop):
        assert not PurchaseOrder.objects.for_business(shop).exists()


# --- The list ----------------------------------------------------------------------------------


def test_the_list_shows_open_orders_and_filters(boss_client, shop, supplier, cement):
    assert "No purchase orders yet" in boss_client.get(LIST).text
    draft = make_order(shop, supplier, [line(cement, "1", "1")])
    sent = make_order(shop, supplier, [line(cement, "1", "1")])
    orders.mark_sent(order=sent, by=None, can_approve=True)
    sent.refresh_from_db()
    assert list(boss_client.get(LIST).context["page"]) == [sent]
    assert list(boss_client.get(LIST, {"show": "draft"}).context["page"]) == [draft]
    assert len(boss_client.get(LIST, {"show": "all"}).context["page"]) == 2
    found = boss_client.get(LIST, {"q": sent.number, "show": "all"})
    assert list(found.context["page"]) == [sent]
    by_name = boss_client.get(LIST, {"q": "mehta", "show": "all"})
    assert len(by_name.context["page"]) == 2
    none = boss_client.get(LIST, {"q": "zzz"})
    assert "No orders match" in none.text


def test_staff_cannot_see_orders(client, shop):
    staff = make_member(shop, SystemRole.STAFF)
    client.force_login(staff.user)
    assert client.get(LIST).status_code == 403


def test_purchases_menu_and_sub_navigation(boss_client, supplier):
    page = boss_client.get(LIST)
    assert reverse("purchasing:order_list") in page.text
    assert 'aria-label="Purchases"' in page.text
    assert reverse("suppliers:supplier_list") in page.text


def test_delivery_place_is_listed_only_when_there_are_several(boss_client, shop, supplier):
    page = _new_form(boss_client, supplier)
    assert page.context["one_place"]
    assert main_location(shop).name in page.text


def test_supplier_pages_show_their_orders(boss_client, shop, supplier, cement):
    sent = make_order(shop, supplier, [line(cement, "1", "1")])
    orders.mark_sent(order=sent, by=None, can_approve=True)
    make_order(shop, supplier, [line(cement, "1", "1")])  # a draft isn't open
    listing = boss_client.get(reverse("suppliers:supplier_list"))
    assert [s.open_orders for s in listing.context["page"]] == [1]
    assert f"{LIST}?supplier={supplier.public_id}" in listing.text
    page = boss_client.get(reverse("suppliers:supplier_detail", args=[supplier.public_id]))
    assert len(page.context["recent_orders"]) == 2
    assert f"{NEW}?supplier={supplier.public_id}" in page.text
    filtered = boss_client.get(LIST, {"supplier": str(supplier.public_id), "show": "all"})
    assert len(filtered.context["page"]) == 2


def test_accountant_sees_supplier_orders_without_new_order(client, shop, supplier):
    member = make_member(shop, SystemRole.ACCOUNTANT)
    client.force_login(member.user)
    page = client.get(reverse("suppliers:supplier_detail", args=[supplier.public_id]))
    assert "No orders to this supplier yet." in page.text
    assert f"{NEW}?supplier=" not in page.text


def test_the_change_page_opens_with_its_totals(boss_client, shop, supplier, cement):
    order = make_order(shop, supplier, [line(cement, "10", "372")])
    page = boss_client.get(_url("order_edit", order))
    assert page.context["totals"].grand_total == order.grand_total == D("4390.00")
    assert "Change the draft order" in page.text
    assert page.context["rows"][0].figures.total == D("4389.60")
