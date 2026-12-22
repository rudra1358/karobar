"""Stock in / out / count / transfer / undo pages, the item picker, the item's ledger
and Home's stock part (Phase 3 step 6). The stock rules themselves are tested in
test_stock.py; these tests check the pages around them."""

import uuid
from decimal import Decimal as D

import pytest
from django.contrib.messages import get_messages
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django_scopes import scope

from apps.accounts.tests.factories import UserFactory
from apps.businesses import services
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business
from apps.inventory import catalogue, stock
from apps.inventory.models import MovementKind, StockLevel, StockMovement
from apps.inventory.tests.factories import main_location, make_item

pytestmark = pytest.mark.django_db

IN = reverse("inventory:stock_in")
OUT = reverse("inventory:stock_out")
COUNT = reverse("inventory:stock_count")
MOVE = reverse("inventory:stock_transfer")
HOME = reverse("core:home")


def _staff(business) -> Client:
    user = UserFactory()
    services.add_member(
        business=business, user=user, role=services.system_role(business, SystemRole.STAFF)
    )
    client = Client()
    client.force_login(user)
    return client


def _url(base, item, **params) -> str:
    query = "&".join(f"{k}={v}" for k, v in {"item": item.public_id, **params}.items())
    return f"{base}?{query}"


def _post(client, base, item, data, **params):
    return client.post(_url(base, item, **params), {"form_key": str(uuid.uuid4()), **data})


def _receive(business, item, quantity, location=None, cost=None):
    return stock.stock_in(
        business=business,
        by=None,
        item=item,
        location=location or main_location(business),
        quantity=D(quantity),
        unit_cost=cost,
    )


def _level(business, item, location=None) -> D:
    with scope(business=business):
        found = StockLevel.objects.filter(item=item, location=location or main_location(business))
        return found.first().quantity if found.exists() else D(0)


def _said(response) -> list[str]:
    return [str(m) for m in get_messages(response.wsgi_request)]


# --- The item picker --------------------------------------------------------------------


def test_from_home_the_page_first_asks_which_item(owner_client, business):
    pipe = make_item(business, "PVC pipe", local_name="પાઇપ")
    make_item(business, "Cement")
    page = owner_client.get(IN, {"q": "pipe"})
    html = page.content.decode()
    assert f"?item={pipe.public_id}" in html
    assert "Cement" not in html
    assert "<html" in html


def test_htmx_gets_only_the_results(owner_client, business):
    make_item(business, "PVC pipe")
    page = owner_client.get(OUT, {"q": "pvc"}, headers={"HX-Request": "true"})
    html = page.content.decode()
    assert "PVC pipe" in html
    assert "<html" not in html and 'id="pick-results"' in html


def test_an_item_of_another_business_is_not_found(owner_client):
    other = make_item(make_business(name="Other Traders"), "Secret item")
    assert owner_client.get(_url(IN, other)).status_code == 404
    assert owner_client.get(f"{IN}?item=not-an-id").status_code == 404


# --- Stock in and out -------------------------------------------------------------------


def test_stock_in_records_and_says_what_is_in_stock_now(owner_client, business):
    item = make_item(business)
    response = _post(
        owner_client,
        IN,
        item,
        {"quantity": "1,000", "location": main_location(business).public_id, "unit_cost": "12"},
    )
    assert response.url == reverse("inventory:item_detail", args=[item.public_id])
    assert _level(business, item) == D(1000)
    item.refresh_from_db()
    assert item.average_cost == D(12)
    assert _said(response) == ["Recorded 1,000 pcs in. In stock now: 1,000 pcs."]


def test_staff_record_stock_in_without_seeing_or_setting_a_cost(business):
    client = _staff(business)
    item = make_item(business)
    page = client.get(_url(IN, item))
    assert "unit_cost" not in page.context["form"].fields
    _post(client, IN, item, {"quantity": "5", "unit_cost": "999"})
    with scope(business=business):
        assert StockMovement.objects.get().unit_cost is None


def test_with_one_location_nobody_is_asked_where(owner_client, business):
    item = make_item(business)
    html = owner_client.get(_url(IN, item)).content.decode()
    assert 'type="hidden" name="location"' in html
    _post(owner_client, IN, item, {"quantity": "5"})  # no location sent: the main one
    assert _level(business, item) == D(5)


def test_stock_out_more_than_there_is_shows_why_next_to_the_quantity(owner_client, business):
    item = make_item(business, "Wire", unit_key="kg")
    _receive(business, item, 3)
    response = _post(owner_client, OUT, item, {"quantity": "5", "reason": "stock_out_used"})
    assert response.status_code == 200
    assert response.context["form"].errors["quantity"] == [
        "Only 3 kg in stock. Record a Stock In first, or ask the owner to allow negative "
        "stock in Settings."
    ]
    assert _level(business, item) == D(3)


def test_stock_out_asks_why(owner_client, business):
    item = make_item(business)
    _receive(business, item, 3)
    response = _post(owner_client, OUT, item, {"quantity": "1"})
    assert response.context["form"].errors["reason"] == ["Choose why the stock went out"]
    _post(owner_client, OUT, item, {"quantity": "1", "reason": "damage_wastage"})
    with scope(business=business):
        assert StockMovement.objects.filter(kind=MovementKind.DAMAGE_WASTAGE).count() == 1


def test_a_double_tap_records_stock_once(owner_client, business):
    item = make_item(business)
    data = {"form_key": str(uuid.uuid4()), "quantity": "5"}
    owner_client.post(_url(IN, item), data)
    response = owner_client.post(_url(IN, item), data)
    assert _level(business, item) == D(5)
    assert "This was already saved." in _said(response)


def test_part_quantities_are_refused_for_counted_units(owner_client, business):
    item = make_item(business)
    response = _post(owner_client, IN, item, {"quantity": "2.5"})
    assert response.context["form"].errors["quantity"] == [
        "Pieces are counted in whole numbers. Enter a number like 3."
    ]


# --- Correct count ----------------------------------------------------------------------


def test_correct_count_shows_the_figure_and_saves_the_difference(owner_client, business):
    item = make_item(business)
    _receive(business, item, 10)
    page = owner_client.get(_url(COUNT, item))
    assert "The app shows 10 pcs." in page.content.decode()
    response = _post(
        owner_client, COUNT, item, {"counted": "8", "expected": "10", "note": "2 broken"}
    )
    assert _level(business, item) == D(8)
    assert _said(response) == ["Count saved: 2 pcs fewer than the app showed. In stock now: 8 pcs."]


def test_a_count_that_matches_changes_nothing(owner_client, business):
    item = make_item(business)
    _receive(business, item, 10)
    response = _post(owner_client, COUNT, item, {"counted": "10", "expected": "10"})
    assert _said(response)[0].startswith("The count matches the app: nothing to change.")
    with scope(business=business):
        assert not StockMovement.objects.filter(kind=MovementKind.COUNT_CORRECTION).exists()


def test_a_count_against_an_old_figure_shows_the_new_one(owner_client, business):
    item = make_item(business)
    _receive(business, item, 10)
    # The page showed 10; meanwhile someone took 3 out.
    stock.stock_out(
        business=business,
        by=None,
        item=item,
        location=main_location(business),
        quantity=D(3),
        reason=MovementKind.STOCK_OUT_SOLD,
    )
    data = {"form_key": str(uuid.uuid4()), "counted": "8", "expected": "10"}
    response = owner_client.post(_url(COUNT, item), data)
    form = response.context["form"]
    assert form.errors["counted"] == [
        "Stock changed while you were counting. Check the new figure and save again."
    ]
    assert form["expected"].value() == "7.000"
    assert "The app shows 7 pcs." in response.content.decode()
    assert _level(business, item) == D(7)
    # Saving again with the new figure (and the same form key) works.
    owner_client.post(_url(COUNT, item), {**data, "expected": "7"})
    assert _level(business, item) == D(8)


def test_with_two_locations_the_count_is_for_the_chosen_one(owner_client, business):
    godown = catalogue.create_location(business=business, by=None, name="Godown")
    item = make_item(business)
    _receive(business, item, 10)
    _receive(business, item, 4, location=godown)
    page = owner_client.get(_url(COUNT, item, location=godown.public_id))
    assert "The app shows 4 pcs at Godown." in page.content.decode()
    _post(
        owner_client,
        COUNT,
        item,
        {"counted": "6", "expected": "4", "location": godown.public_id},
        location=godown.public_id,
    )
    assert (_level(business, item), _level(business, item, godown)) == (D(10), D(6))


# --- Moving stock -----------------------------------------------------------------------


def test_with_one_location_moving_stock_explains_why_it_cant(owner_client, business):
    item = make_item(business)
    page = owner_client.get(_url(MOVE, item))
    assert page.context["form"] is None
    assert "once there are two locations" in page.content.decode()


def test_moving_stock_between_locations(owner_client, business):
    godown = catalogue.create_location(business=business, by=None, name="Godown")
    main = main_location(business)
    item = make_item(business)
    _receive(business, item, 10)
    response = _post(
        owner_client,
        MOVE,
        item,
        {"quantity": "4", "from_location": main.public_id, "to_location": godown.public_id},
    )
    assert (_level(business, item), _level(business, item, godown)) == (D(6), D(4))
    assert _said(response) == ["Moved 4 pcs from Main to Godown. In stock now: 10 pcs."]
    same = _post(
        owner_client,
        MOVE,
        item,
        {"quantity": "1", "from_location": main.public_id, "to_location": main.public_id},
    )
    assert same.context["form"].errors["to_location"] == [
        "Choose a different location to move it to"
    ]


# --- The ledger and undo ----------------------------------------------------------------


def test_the_item_page_lists_entries_and_the_buttons_each_person_may_use(owner_client, business):
    item = make_item(business)
    _receive(business, item, 10, cost=D(5))
    url = reverse("inventory:item_detail", args=[item.public_id])
    owner = owner_client.get(url).content.decode()
    for text in ("Stock in", "Stock out", "Correct count", "Undo", "+10 pcs", "10 pcs left"):
        assert text in owner
    assert "₹5.00 per pcs" in owner
    staff = _staff(business).get(url).content.decode()
    assert "Stock out" in staff and "+10 pcs" in staff
    assert "Correct count" not in staff and "Undo" not in staff and "₹" not in staff


def test_undo_cancels_the_entry_and_keeps_both(owner_client, business):
    item = make_item(business)
    posting = _receive(business, item, 10)
    movement = posting.movements[0]
    url = reverse("inventory:movement_undo", args=[movement.public_id])
    assert "Undo this entry?" in owner_client.get(url).content.decode()
    response = owner_client.post(url, {"form_key": str(uuid.uuid4()), "note": "typed twice"})
    assert _level(business, item) == D(0)
    assert _said(response) == ["The entry is undone. In stock now: 0 pcs."]
    with scope(business=business):
        assert StockMovement.objects.count() == 2
    detail = owner_client.get(reverse("inventory:item_detail", args=[item.public_id]))
    rows = detail.context["recent"]
    assert [(m.kind, undoable) for m, undoable in rows] == [
        (MovementKind.REVERSAL, False),  # an undo can't be undone
        (MovementKind.STOCK_IN_OTHER, False),  # already undone
    ]
    again = owner_client.post(url, {"form_key": str(uuid.uuid4())})
    assert again.context["form"].non_field_errors() == ["This entry has already been undone."]


def test_undoing_a_stock_in_that_was_used_says_why_it_cant(owner_client, business):
    item = make_item(business)
    movement = _receive(business, item, 10).movements[0]
    stock.stock_out(
        business=business,
        by=None,
        item=item,
        location=main_location(business),
        quantity=D(8),
        reason=MovementKind.STOCK_OUT_USED,
    )
    url = reverse("inventory:movement_undo", args=[movement.public_id])
    response = owner_client.post(url, {"form_key": str(uuid.uuid4())})
    assert response.context["form"].non_field_errors()[0].startswith("Only 2 pcs in stock.")


def test_the_history_page_shows_every_entry_by_page(owner_client, business):
    item = make_item(business)
    for _ in range(55):
        _receive(business, item, 1)
    url = reverse("inventory:item_history", args=[item.public_id])
    first = owner_client.get(url)
    assert len(first.context["rows"]) == 50
    assert len(owner_client.get(url, {"page": 2}).context["rows"]) == 5
    detail = owner_client.get(reverse("inventory:item_detail", args=[item.public_id]))
    assert len(detail.context["recent"]) == 10
    assert detail.context["more_history"]


def test_the_item_page_takes_the_same_queries_for_2_entries_or_12(owner_client, business):
    item = make_item(business)
    url = reverse("inventory:item_detail", args=[item.public_id])

    def queries():
        with CaptureQueriesContext(connection) as captured:
            owner_client.get(url)
        return len(captured)

    for _ in range(2):
        _receive(business, item, 1)
    queries()  # the first request also loads the session
    few = queries()
    for _ in range(10):
        _receive(business, item, 1)
    assert queries() == few


# --- Home -------------------------------------------------------------------------------


def test_home_has_quick_actions_and_the_low_stock_count(owner_client, business):
    make_item(business, "Never stocked")
    low = make_item(business, "Low", reorder_level=D(10))
    _receive(business, low, 2)
    plenty = make_item(business, "Plenty", reorder_level=D(10))
    _receive(business, plenty, 50)
    html = owner_client.get(HOME).content.decode()
    assert f'href="{IN}"' in html and f'href="{OUT}"' in html
    assert "2 items are low or out of stock" in html
    assert "/stock/?stock=low" in html


def test_home_without_items_invites_the_owner_to_add_some(owner_client):
    html = owner_client.get(HOME).content.decode()
    assert "Add an item" in html
    assert f'href="{IN}"' not in html


def test_home_without_stock_permissions_shows_no_stock_part(business):
    from apps.businesses import roles

    user = UserFactory()
    role = roles.create_role(
        business=business, name="Tasks only", permissions=["tasks.manage"], by=None
    )
    services.add_member(business=business, user=user, role=role)
    client = Client()
    client.force_login(user)
    make_item(business)
    html = client.get(HOME).content.decode()
    assert "low or out of stock" not in html and f'href="{IN}"' not in html
