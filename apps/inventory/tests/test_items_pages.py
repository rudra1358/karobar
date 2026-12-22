"""The items list, adding and changing items, and the item's page (Phase 3 step 5)."""

import re
import uuid
from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django_scopes import scope

from apps.accounts.tests.factories import UserFactory
from apps.businesses import roles, services
from apps.businesses.models import AuditEvent
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.core.forms import NumberField
from apps.core.templatetags.core import lang_of
from apps.gst.models import GstRate
from apps.inventory import catalogue, stock
from apps.inventory.item_list import Filters, status
from apps.inventory.item_list import items as list_items
from apps.inventory.models import Item, StockLevel
from apps.inventory.tests.factories import main_location, make_item, unit

pytestmark = pytest.mark.django_db

LIST = reverse("inventory:item_list")
CREATE = reverse("inventory:item_create")


def _client_for(business, role_key=SystemRole.STAFF, permissions=None) -> Client:
    """A browser signed in as a new member: a system role, or a custom role with
    exactly `permissions`."""
    user = UserFactory()
    if permissions is None:
        role = services.system_role(business, role_key)
    else:
        role = roles.create_role(
            business=business, name=f"Role {uuid.uuid4().hex[:6]}", permissions=permissions, by=None
        )
    services.add_member(business=business, user=user, role=role)
    client = Client()
    client.force_login(user)
    return client


def _form(business, **values) -> dict:
    data = {
        "form_key": str(uuid.uuid4()),
        "name": "PVC pipe 1 inch",
        "unit": str(unit(business, "pcs").public_id),
    }
    data.update(values)
    return data


def _receive(business, item, quantity, cost=None, location=None):
    stock.stock_in(
        business=business,
        by=None,
        item=item,
        location=location or main_location(business),
        quantity=D(quantity),
        unit_cost=cost,
    )


def _names(business, **filters) -> list[str]:
    with scope(business=business):
        return [item.name for item in list_items(business, Filters(**filters))]


# --- Adding an item ---------------------------------------------------------------------


def test_an_owner_adds_an_item_with_its_opening_stock(owner_client, business):
    response = owner_client.post(
        CREATE,
        _form(business, purchase_price="1,250.50", opening_quantity="12", reorder_level="5"),
    )
    with scope(business=business):
        item = Item.objects.get(name="PVC pipe 1 inch")
        level = StockLevel.objects.get(item=item, location=main_location(business))
        actions = list(AuditEvent.objects.values_list("action", flat=True).order_by("id"))
    assert response.url == reverse("inventory:item_detail", args=[item.public_id])
    assert item.code == "ITEM-0001"
    assert (item.purchase_price, item.reorder_level) == (D("1250.50"), D(5))
    assert level.quantity == D(12)
    assert item.average_cost == D("1250.50")  # opening stock valued at the purchase price
    assert actions[-2:] == ["item.created", "stock.opening"]


def test_add_and_start_another_comes_back_to_an_empty_form(owner_client, business):
    response = owner_client.post(CREATE, {**_form(business), "add_another": "1"})
    assert response.url == CREATE


def test_a_double_tap_adds_the_item_once(owner_client, business):
    data = _form(business, opening_quantity="3")
    owner_client.post(CREATE, data)
    response = owner_client.post(CREATE, data, follow=True)
    with scope(business=business):
        assert Item.objects.count() == 1
        assert StockLevel.objects.get().quantity == D(3)
    assert "This item was already added." in response.content.decode()


def test_part_of_a_piece_is_refused_and_nothing_is_saved(owner_client, business):
    response = owner_client.post(CREATE, _form(business, opening_quantity="2.5"))
    assert response.status_code == 200
    assert response.context["form"].errors["opening_quantity"] == [
        "Pieces are counted in whole numbers. Enter a number like 3."
    ]
    with scope(business=business):
        assert not Item.objects.exists()
    # The same form can be sent again once it's fixed: the failed try didn't use the key.
    fixed = {**response.context["form"].data.dict(), "opening_quantity": "2"}
    owner_client.post(CREATE, fixed)
    with scope(business=business):
        assert Item.objects.count() == 1


def test_a_reorder_level_in_part_pieces_is_refused(business):
    with pytest.raises(ValidationError) as error:
        make_item(business, reorder_level=D("2.5"))
    assert "reorder_level" in error.value.message_dict
    make_item(business, "Wire", unit_key="metre", reorder_level=D("2.5"))  # metres can


def test_a_unit_or_category_of_another_business_is_refused(owner_client, business):
    other = make_business(name="Other Traders")
    pipes = catalogue.create_category(business=other, by=None, name="Pipes")
    response = owner_client.post(
        CREATE,
        _form(business, category=str(pipes.public_id), unit=str(unit(other).public_id)),
    )
    errors = response.context["form"].errors
    assert errors["category"] == ["Choose a category from the list"]
    assert errors["unit"] == ["Choose a unit from the list"]


@pytest.mark.parametrize(
    ("typed", "value"),
    [("1,25,000", D(125000)), ("₹ 395.50", D("395.50")), ("૧૨.૫", D("12.5")), ("१०", D(10))],
)
def test_numbers_are_read_the_way_people_type_them(typed, value):
    assert NumberField(decimal_places=3, max_digits=14).clean(typed) == value


def test_names_in_gujarati_or_hindi_get_a_lang_attribute():
    assert (lang_of("સિમેન્ટ"), lang_of("सीमेंट"), lang_of("Cement"), lang_of(None)) == (
        "gu",
        "hi",
        "",
        "",
    )


# --- Changing an item -------------------------------------------------------------------


def test_an_owner_changes_an_item(owner_client, business):
    item = make_item(business, purchase_price=D(400))
    data = _form(business, name="PVC pipe 1 inch (6 m)", purchase_price="412", code=item.code)
    del data["form_key"]
    response = owner_client.post(reverse("inventory:item_edit", args=[item.public_id]), data)
    item.refresh_from_db()
    assert response.url == reverse("inventory:item_detail", args=[item.public_id])
    assert (item.name, item.purchase_price) == ("PVC pipe 1 inch (6 m)", D(412))
    with scope(business=business):
        changes = AuditEvent.objects.get(action="item.updated").changes
    assert changes == {
        "item_name": ["PVC pipe 1 inch", "PVC pipe 1 inch (6 m)"],
        "purchase_price": ["400", "412"],
    }


def test_someone_who_cant_see_prices_can_edit_without_losing_the_price(business):
    client = _client_for(business, permissions=["items.view", "items.manage"])
    item = make_item(business, purchase_price=D(400))
    url = reverse("inventory:item_edit", args=[item.public_id])
    page = client.get(url)
    assert "purchase_price" not in page.context["form"].fields
    assert "400.00" not in page.content.decode()
    client.post(url, {"name": "PVC pipe", "unit": str(item.unit.public_id), "code": item.code})
    item.refresh_from_db()
    assert (item.name, item.purchase_price) == ("PVC pipe", D(400))


def test_an_archived_unit_stays_on_the_items_form(owner_client, business):
    item = make_item(business, "Cement", unit_key="bag")
    catalogue.archive_unit(unit=unit(business, "bag"), by=None)
    page = owner_client.get(reverse("inventory:item_edit", args=[item.public_id]))
    assert item.unit in page.context["form"].fields["unit"].queryset
    new = owner_client.get(CREATE)
    assert item.unit not in new.context["form"].fields["unit"].queryset


def test_a_retired_gst_rate_is_offered_only_to_an_item_that_has_it(owner_client, business):
    retired = GstRate.objects.get(rate=28)
    item = make_item(business)
    with scope(business=business):
        Item.objects.filter(pk=item.pk).update(gst_rate=retired)
    page = owner_client.get(reverse("inventory:item_edit", args=[item.public_id]))
    assert retired in page.context["form"].fields["gst_rate"].queryset
    assert retired not in owner_client.get(CREATE).context["form"].fields["gst_rate"].queryset


def test_archive_and_restore(owner_client, business):
    item = make_item(business)
    owner_client.post(reverse("inventory:item_archive", args=[item.public_id]))
    assert _names(business) == []
    assert _names(business, archived=True) == ["PVC pipe 1 inch"]
    page = owner_client.get(reverse("inventory:item_detail", args=[item.public_id]))
    assert "Restore item" in page.content.decode()
    owner_client.post(reverse("inventory:item_restore", args=[item.public_id]))
    assert _names(business) == ["PVC pipe 1 inch"]


# --- Search, filters, sorting -----------------------------------------------------------


def test_search_finds_name_local_name_and_code(business):
    make_item(business, "Cement OPC 53 grade", local_name="સિમેન્ટ", code="CEM-53")
    make_item(business, "White cement putty")
    make_item(business, "PVC pipe")
    assert _names(business, search="cement") == ["Cement OPC 53 grade", "White cement putty"]
    assert _names(business, search="સિમેનટ") == ["Cement OPC 53 grade"]  # virama ignored
    assert _names(business, search="cem-53") == ["Cement OPC 53 grade"]
    assert _names(business, search="putty cement") == ["White cement putty"]  # any order
    assert _names(business, search="tile") == []


def test_names_sort_in_the_readers_language(business):
    for name in ("ખાંડ", "કપાસ", "ઘઉં"):
        make_item(business, name)
    with scope(business=business):
        found = [i.name for i in list_items(business, Filters(), language="gu")]
    assert found == ["કપાસ", "ખાંડ", "ઘઉં"]  # ક ખ ઘ: Gujarati alphabet order


def test_low_and_out_of_stock(business):
    low = make_item(business, "Low", reorder_level=D(10))
    exactly = make_item(business, "At the level", reorder_level=D(10))
    plenty = make_item(business, "Plenty", reorder_level=D(10))
    make_item(business, "None ever")  # no stock and no reorder level: out of stock
    no_level = make_item(business, "No level")  # some stock, no level: never low
    _receive(business, low, 4)
    _receive(business, exactly, 10)
    _receive(business, plenty, 11)
    _receive(business, no_level, 1)
    assert _names(business, stock="low") == ["At the level", "Low", "None ever"]
    assert _names(business, stock="out") == ["None ever"]
    with scope(business=business):
        statuses = {i.name: status(i) for i in list_items(business, Filters())}
    assert statuses == {
        "At the level": "low",
        "Low": "low",
        "No level": "",
        "None ever": "out",
        "Plenty": "",
    }


def test_a_category_includes_the_categories_inside_it(business):
    pipes = catalogue.create_category(business=business, by=None, name="Pipes")
    pvc = catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    make_item(business, "Pipe bend", category=pipes)
    make_item(business, "PVC pipe", category=pvc)
    make_item(business, "Cement")
    assert _names(business, category=pipes) == ["Pipe bend", "PVC pipe"]
    assert _names(business, category=pvc) == ["PVC pipe"]


def test_a_chosen_location_shows_its_own_quantity(owner_client, business):
    godown = catalogue.create_location(business=business, by=None, name="Godown")
    item = make_item(business, reorder_level=D(5))
    _receive(business, item, 8)
    _receive(business, item, 2, location=godown)
    page = owner_client.get(LIST, {"location": str(godown.public_id)})
    ((listed, status),) = page.context["rows"]
    assert (listed.shown, listed.in_stock, status) == (D(2), D(10), "")
    assert "In stock at Godown" in page.content.decode()


def test_with_one_location_there_is_no_location_filter(owner_client):
    assert "location" not in owner_client.get(LIST).context["form"].fields


def test_sorting_by_least_in_stock_and_by_value(business):
    a, b = make_item(business, "A"), make_item(business, "B")
    _receive(business, a, 5, cost=D(100))  # worth 500
    _receive(business, b, 2, cost=D(1000))  # worth 2,000
    assert _names(business, sort="stock") == ["B", "A"]
    assert _names(business, sort="value") == ["B", "A"]


def test_odd_filter_values_are_ignored_not_an_error(owner_client, business):
    make_item(business)
    page = owner_client.get(LIST, {"category": "not-a-uuid", "sort": "price", "stock": "x"})
    assert page.status_code == 200
    assert len(page.context["rows"]) == 1


def test_chips_remove_one_filter_each(owner_client, business):
    make_item(business)
    page = owner_client.get(LIST, {"q": "pipe", "stock": "low"})
    chips = dict(page.context["chips"])
    assert chips == {"“pipe”": "stock=low", "Low or out of stock": "q=pipe"}


# --- Who sees what ----------------------------------------------------------------------


def test_the_owner_sees_quantities_values_and_the_total(owner_client, business):
    item = make_item(business, "Cement", unit_key="bag")
    _receive(business, item, 86, cost=D(372))
    page = owner_client.get(LIST)
    html = page.content.decode()
    assert "86 bag" in html
    assert "₹31,992.00" in html
    assert page.context["total_value"] == D(31992)


def test_staff_see_quantities_but_no_money(business):
    client = _client_for(business, SystemRole.STAFF)
    item = make_item(business, "Cement", unit_key="bag", purchase_price=D(372))
    _receive(business, item, 86, cost=D(372))
    html = client.get(LIST).content.decode()
    assert "86 bag" in html
    assert "Stock value" not in html and "₹" not in html
    detail = client.get(reverse("inventory:item_detail", args=[item.public_id])).content.decode()
    assert "86 bag" in detail
    assert "₹" not in detail and "Average cost" not in detail
    assert "Add an item" not in html  # staff don't add items


def test_without_stock_view_there_are_no_quantities(business):
    client = _client_for(business, permissions=["items.view"])
    item = make_item(business, "Cement", unit_key="bag")
    _receive(business, item, 86)
    page = client.get(LIST)
    assert "stock" not in page.context["form"].fields
    assert not _shows_number(page, "86")
    detail = client.get(reverse("inventory:item_detail", args=[item.public_id]))
    assert not _shows_number(detail, "86")


def _shows_number(response, number: str) -> bool:
    """Whether the page's text (not its tags: tokens and IDs are random) has the number."""
    text = re.sub(r"<[^>]*>", " ", response.content.decode())
    return re.search(rf"(?<![\w.,]){re.escape(number)}(?![\w.,])", text) is not None


def test_staff_without_stock_adjust_get_no_opening_stock_box(business):
    client = _client_for(business, permissions=["items.view", "items.manage"])
    assert "opening_quantity" not in client.get(CREATE).context["form"].fields


def test_an_empty_business_is_told_what_to_do_first(owner_client):
    html = owner_client.get(LIST).content.decode()
    assert "No items yet" in html


# --- Speed: no query per row (brief 15) ---------------------------------------------------


def _queries(client) -> int:
    with CaptureQueriesContext(connection) as queries:
        assert client.get(LIST).status_code == 200
    return len(queries)


def test_the_list_takes_the_same_queries_for_3_items_or_40(owner_client, business):
    pipes = catalogue.create_category(business=business, by=None, name="Pipes")
    pvc = catalogue.create_category(business=business, by=None, name="PVC", parent=pipes)
    catalogue.create_location(business=business, by=None, name="Godown")

    def add(n):
        item = make_item(business, f"Item {n:02}", category=pvc, reorder_level=D(5))
        _receive(business, item, n + 1, cost=D(10))

    for n in range(3):
        add(n)
    _queries(owner_client)  # the first request also loads the session and last-active time
    few = _queries(owner_client)
    for n in range(3, 40):
        add(n)
    assert _queries(owner_client) == few


def test_a_member_of_another_business_cant_see_these_items(business):
    item = make_item(business)
    stranger = make_member(make_business(name="Other Traders")).user
    client = Client()
    client.force_login(stranger)
    assert client.get(reverse("inventory:item_detail", args=[item.public_id])).status_code == 404
    assert "PVC pipe" not in client.get(LIST).content.decode()


def test_filters_are_not_each_labelled_optional(owner_client, business):
    make_item(business)
    assert "(optional)" not in owner_client.get(LIST).content.decode()
