"""The receive pages (Phase 4 step 7): what staff see and don't see, receiving an order,
goods without an order, the bill and its photo, undo, and where receipts are listed."""

import io
import uuid
from decimal import Decimal as D

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse
from django_scopes import scope
from PIL import Image

from apps.businesses import services
from apps.businesses.numbering import business_today
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.inventory import catalogue
from apps.inventory.models import StockLevel
from apps.inventory.tests.factories import main_location, make_item
from apps.purchasing import orders, receiving
from apps.purchasing.models import GoodsReceipt, OrderStatus, PurchaseOrder
from apps.purchasing.receiving import OrderArrival, WalkInArrival
from apps.purchasing.tests.factories import gst_business, gst_supplier, line, make_order, rate

pytestmark = pytest.mark.django_db

HOME = reverse("purchasing:receive_home")
NEW = reverse("purchasing:receive_new")
ITEMS = reverse("purchasing:receive_items")
LIST = reverse("purchasing:receipt_list")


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
def staff(shop):
    return signed_in(shop, SystemRole.STAFF)


@pytest.fixture
def accountant(shop):
    return signed_in(shop, SystemRole.ACCOUNTANT)


@pytest.fixture
def supplier(shop):
    return gst_supplier(shop)


@pytest.fixture
def cement(shop):
    return make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))


@pytest.fixture
def order(shop, supplier, cement):
    pipe = make_item(shop, "GI pipe 1 inch", unit_key="pcs", gst_rate=rate(18))
    draft = make_order(shop, supplier, [line(cement, "1250", "372"), line(pipe, "10", "640")])
    return orders.mark_sent(order=draft, by=None, can_approve=True)


@pytest.fixture
def receipt(shop, supplier, cement):
    return receiving.receive_walk_in(
        business=shop,
        by=None,
        supplier=supplier,
        location=main_location(shop),
        arrivals=[WalkInArrival(cement, D(5), D("372"))],
        details=receiving.Details(bill_number="MS-77"),
    )


def url(name, thing) -> str:
    return reverse(f"purchasing:{name}", args=[thing.public_id])


def page(client, address, **query) -> str:
    response = client.get(address, query)
    assert response.status_code == 200
    return response.content.decode()


def boxes(order, *quantities) -> dict:
    """What the receive page sends for these quantities, one for each line."""
    with scope(business=order.business):
        lines = list(order.lines.order_by("position"))
    return {
        f"l-{each.public_id.hex}-quantity": quantity
        for each, quantity in zip(lines, quantities, strict=True)
    }


def details(shop, **more) -> dict:
    return {
        "form_key": str(uuid.uuid4()),
        "location": str(main_location(shop).public_id),
        "received_date": business_today(shop).isoformat(),
        **more,
    }


def in_stock(item) -> D:
    with scope(business=item.business):
        return sum(
            StockLevel.objects.filter(item=item).values_list("quantity", flat=True), start=D(0)
        )


def last_receipt(shop) -> GoodsReceipt | None:
    with scope(business=shop):
        return GoodsReceipt.objects.for_business(shop).order_by("pk").last()


def photo(name="bill.jpg") -> SimpleUploadedFile:
    out = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(out, "JPEG")
    return SimpleUploadedFile(name, out.getvalue(), content_type="image/jpeg")


# --- What is waiting -------------------------------------------------------------------------


def test_staff_find_the_order_from_home_without_any_price(staff, order):
    assert HOME in page(staff, reverse("core:home"))
    text = page(staff, HOME)
    assert order.number in text and "Mehta Steel" in text and "2 items due" in text
    assert url("receive_order", order) in text
    text = page(staff, url("receive_order", order))
    assert "Cement OPC 53" in text and "Ordered 1,250 bag" in text
    assert 'value="1250"' in text  # filled in with what is due, without the comma
    assert "₹" not in text
    assert "Bill amount" not in text


def test_only_orders_waiting_for_goods_are_listed(owner, shop, supplier, cement):
    make_order(shop, supplier, [line(cement, "1", "1")])  # a draft
    text = page(owner, HOME)
    assert "No order is waiting for goods." in text
    placed = make_order(shop, supplier, [line(cement, "1", "1")])
    placed = orders.mark_sent(order=placed, by=None, can_approve=True)
    assert placed.number in page(owner, HOME, q="mehta")
    assert "Nothing matches" in page(owner, HOME, q="nobody")
    with scope(business=shop):
        PurchaseOrder.objects.filter(pk=placed.pk).update(expected_date="2026-01-05")
    assert "Late, due 05/01/2026" in page(owner, HOME)


# --- Receiving an order ----------------------------------------------------------------------


def test_staff_receive_a_part(staff, order, shop, cement):
    data = {**boxes(order, "1,000", ""), **details(shop), "bill_amount": "1"}
    response = staff.post(url("receive_order", order), data, follow=True)
    text = response.content.decode()
    receipt = last_receipt(shop)
    assert f"{receipt.number} is saved. The goods are in stock." in text
    assert "₹" not in text
    assert in_stock(cement) == 1000
    # They have no amount box, so the amount sent anyway is ignored: 3,72,000 + 18%.
    assert receipt.bill_amount == D("438960.00")
    order.refresh_from_db()
    assert order.status == OrderStatus.PARTLY_RECEIVED
    text = page(staff, url("receive_order", order))
    assert "1,000 bag came" in text and "250 bag due" in text and 'value="250"' in text


def test_the_owner_receives_the_rest_with_the_bill(owner, order, shop):
    data = {
        **boxes(order, "1250", "10"),
        **details(shop, bill_number="MS/114", bill_amount="5,56,000", notes="2 torn"),
        "bill_date": business_today(shop).isoformat(),
        "bill_photo": photo(),
    }
    response = owner.post(url("receive_order", order), data, follow=True)
    text = response.content.decode()
    assert f"Everything on {order.number} has come." in text
    receipt = last_receipt(shop)
    assert receipt.bill_amount == D("556000.00")
    assert "₹5,56,000.00" in text
    assert "Worked out from the rates" in text and "₹5,56,252.00" in text
    assert f'src="{url("receipt_photo", receipt)}"' in text


def test_mistakes_show_next_to_the_box_and_nothing_is_saved(owner, order, shop, cement):
    data = {**boxes(order, "1300", "x"), **details(shop), "bill_photo": photo()}
    text = owner.post(url("receive_order", order), data).content.decode()
    assert "Line 2: Enter a number, like 12 or 12.5" in text
    assert "Choose the photo again" in text
    data = {**boxes(order, "1300", "0"), **details(shop)}
    text = owner.post(url("receive_order", order), data).content.decode()
    assert "Line 1: Only 1,250 bag still due on this order." in text
    data = {**boxes(order, "0", ""), **details(shop)}
    text = owner.post(url("receive_order", order), data).content.decode()
    assert "Enter how much came for at least one item." in text
    broken = SimpleUploadedFile("bill.jpg", b"not a photo", content_type="image/jpeg")
    data = {**boxes(order, "1", ""), **details(shop), "bill_photo": broken}
    text = owner.post(url("receive_order", order), data).content.decode()
    assert "This file can&#x27;t be opened." in text
    assert last_receipt(shop) is None
    assert in_stock(cement) == 0


def test_a_line_that_came_in_full_meanwhile_says_so(owner, order, shop):
    """Two people have the page open; the first one receives all the cement."""
    late = {**boxes(order, "1250", "10"), **details(shop)}
    with scope(business=shop):
        cement_line = order.lines.order_by("position").first()
    receiving.receive_order(
        order=order,
        by=None,
        location=main_location(shop),
        arrivals=[OrderArrival(cement_line, D(1250))],
    )
    text = owner.post(url("receive_order", order), late).content.decode()
    assert "Line 1: All of this item has already come." in text


def test_a_second_tap_saves_once(owner, order, shop, cement):
    data = {**boxes(order, "5", ""), **details(shop)}
    owner.post(url("receive_order", order), data)
    response = owner.post(url("receive_order", order), data, follow=True)
    assert "This was already saved." in response.content.decode()
    assert in_stock(cement) == 5


def test_receiving_more_than_ordered(owner, order, shop, cement):
    assert "Why more came" not in page(owner, url("receive_order", order))
    services.set_purchase_rules(business=shop, by=None, allow_over_receiving=True)
    assert "Why more came" in page(owner, url("receive_order", order))
    data = {**boxes(order, "1260", ""), **details(shop)}
    text = owner.post(url("receive_order", order), data).content.decode()
    assert "Say why more came than was ordered" in text
    data["over_reason"] = "They sent 10 free"
    owner.post(url("receive_order", order), data)
    assert in_stock(cement) == 1260
    assert last_receipt(shop).over_reason == "They sent 10 free"


def test_an_order_that_isnt_waiting_sends_you_back(owner, order):
    orders.cancel(order=order, by=None, reason="No")
    response = owner.get(url("receive_order", order), follow=True)
    assert f"{order.number} isn&#x27;t waiting for goods." in response.content.decode()


def test_the_location_is_asked_only_when_there_are_several(owner, order, shop, cement):
    assert "Where the goods went" not in page(owner, url("receive_order", order))
    godown = catalogue.create_location(business=shop, by=None, name="Godown")
    assert "Where the goods went" in page(owner, url("receive_order", order))
    data = {**boxes(order, "3", ""), **details(shop, location=str(godown.public_id))}
    owner.post(url("receive_order", order), data)
    with scope(business=shop):
        assert StockLevel.objects.get(item=cement, location=godown).quantity == 3
    # Another business's location is not on the list.
    theirs = main_location(make_business(name="Other"))
    data = {**boxes(order, "3", ""), **details(shop, location=str(theirs.public_id))}
    text = owner.post(url("receive_order", order), data).content.decode()
    assert "Choose a location from the list" in text


# --- Without an order ------------------------------------------------------------------------


def test_goods_without_an_order_without_javascript(owner, shop, supplier, cement):
    """Find, Add, Remove and Save are ordinary buttons that send the page back."""
    assert f"{NEW}?supplier={supplier.public_id}" in page(owner, NEW)
    assert "What came?" in page(owner, NEW, supplier=supplier.public_id)
    data = details(shop, supplier=str(supplier.public_id), q="cem")
    text = owner.post(NEW, {**data, "find": "1"}).content.decode()
    assert f'value="{cement.public_id}"' in text
    response = owner.post(NEW, {**data, "add_item": str(cement.public_id)})
    row = response.context["rows"][0]
    sent = {**data, "row": row.key, f"{row.prefix}-item": str(cement.public_id)}

    text = owner.post(NEW, sent).content.decode()
    assert "Line 1: Enter the quantity" in text
    assert owner.post(NEW, {**sent, "remove": row.key}).context["rows"] == []
    assert "Add at least one item." in owner.post(NEW, data).content.decode()

    sent |= {f"{row.prefix}-quantity": "10", f"{row.prefix}-rate": "372"}
    response = owner.post(NEW, sent)
    receipt = last_receipt(shop)
    assert response.url == url("receipt_detail", receipt)
    assert receipt.bill_amount == D("4390.00")
    assert in_stock(cement) == 10


def test_htmx_brings_items_and_one_line(owner, staff, shop, cement):
    text = page(owner, ITEMS, q="cem")
    assert f"{ITEMS}?item={cement.public_id}" in text
    assert "Rate (₹ per bag)" in page(owner, ITEMS, item=cement.public_id)
    text = page(staff, ITEMS, item=cement.public_id)
    assert "Quantity (bag)" in text and "Rate" not in text


def test_staff_receive_without_an_order_and_the_owner_adds_the_amount(
    owner, staff, shop, supplier, cement
):
    key = "0a1b2c3d"
    data = {
        **details(shop, supplier=str(supplier.public_id)),
        "row": key,
        f"l-{key}-item": str(cement.public_id),
        f"l-{key}-quantity": "10",
        f"l-{key}-rate": "1",  # not one of their boxes: ignored
    }
    staff.post(NEW, data)
    receipt = last_receipt(shop)
    assert receipt.bill_amount is None
    text = page(owner, url("receipt_detail", receipt))
    assert "The bill amount isn't filled in yet" in text
    assert "No amount" in page(owner, LIST)
    assert "amount" not in page(staff, url("receipt_detail", receipt))

    response = owner.post(
        url("receipt_bill", receipt),
        {"bill_number": "R-1", "bill_amount": "4,390", "bill_photo": photo()},
        follow=True,
    )
    assert "The bill details are saved." in response.content.decode()
    receipt.refresh_from_db()
    assert receipt.bill_amount == D("4390.00")
    # Staff can add the photo again, and the amount they can't see stays.
    staff.post(url("receipt_bill", receipt), {"bill_number": "R-2"})
    receipt.refresh_from_db()
    assert (receipt.bill_number, receipt.bill_amount) == ("R-2", D("4390.00"))
    assert receipt.bill_file


def test_another_businesss_supplier_or_item_isnt_found(owner, shop, supplier):
    other = make_business(name="Other")
    theirs = gst_supplier(other)
    assert owner.get(NEW, {"supplier": theirs.public_id}).status_code == 404
    key = "0a1b2c3d"
    data = {
        **details(shop, supplier=str(supplier.public_id)),
        "row": key,
        f"l-{key}-item": str(make_item(other, "Theirs").public_id),
        f"l-{key}-quantity": "10",
    }
    text = owner.post(NEW, data).content.decode()
    assert "Line 1: Choose an item from the list" in text


# --- Receipts --------------------------------------------------------------------------------


def test_the_photo_is_only_for_people_who_see_prices(owner, staff, accountant, receipt):
    assert owner.get(url("receipt_photo", receipt)).status_code == 404  # none yet
    staff.post(url("receipt_bill", receipt), {"bill_photo": photo()})
    response = owner.get(url("receipt_photo", receipt))
    assert response["Content-Type"] == "image/jpeg"
    assert "no-store" in response["Cache-Control"]
    assert response["X-Content-Type-Options"] == "nosniff"
    assert response["Content-Disposition"].startswith('inline; filename="GRN-')
    assert b"".join(response.streaming_content).startswith(b"\xff\xd8")
    assert accountant.get(url("receipt_photo", receipt)).status_code == 200
    # The bill shows prices, so not even the person who took the photo gets it back.
    assert staff.get(url("receipt_photo", receipt)).status_code == 403
    assert url("receipt_photo", receipt) not in page(staff, url("receipt_detail", receipt))
    other = signed_in(make_business(name="Other"), SystemRole.OWNER)
    assert other.get(url("receipt_photo", receipt)).status_code == 404


def test_the_list_finds_a_receipt_by_bill_or_supplier(owner, accountant, receipt, supplier):
    assert receipt.number in page(owner, LIST, q="ms-77")
    assert receipt.number in page(owner, LIST, q="mehta")
    assert "Nothing matches." in page(owner, LIST, q="nothing")
    assert receipt.number in page(owner, LIST, supplier=supplier.public_id)
    # An accountant looks but doesn't receive.
    text = page(accountant, LIST)
    assert receipt.number in text and HOME not in text
    assert "Change bill details" not in page(accountant, url("receipt_detail", receipt))
    assert accountant.get(HOME).status_code == 403


def test_the_same_bill_number_again_gives_a_warning(owner, order, receipt, shop):
    data = {**boxes(order, "1", ""), **details(shop, bill_number="ms-77")}
    response = owner.post(url("receive_order", order), data, follow=True)
    assert f"{receipt.number} from this supplier has the same bill number." in (
        response.content.decode()
    )


def test_undo_from_the_page(owner, staff, receipt, cement):
    assert "Undo receipt" not in page(staff, url("receipt_detail", receipt))
    assert staff.get(url("receipt_undo", receipt)).status_code == 403
    assert "5 bag" in page(owner, url("receipt_undo", receipt))
    text = owner.post(url("receipt_undo", receipt), {"reason": " "}).content.decode()
    assert "Say why the receipt is undone" in text
    assert in_stock(cement) == 5
    response = owner.post(url("receipt_undo", receipt), {"reason": "Typed twice"}, follow=True)
    text = response.content.decode()
    assert "is undone. The goods are out of stock again." in text
    assert "Typed twice" in text and "these goods are not in stock" in text
    assert "Undo receipt" not in text and "Change bill details" not in text
    assert in_stock(cement) == 0
    for name in ("receipt_undo", "receipt_bill"):  # nothing more to do here
        assert owner.get(url(name, receipt)).url == url("receipt_detail", receipt)


def test_receipts_show_on_the_order_the_supplier_and_the_item(owner, staff, order, shop, cement):
    assert url("receive_order", order) in page(owner, url("order_detail", order))
    owner.post(url("receive_order", order), {**boxes(order, "5", ""), **details(shop)})
    receipt = last_receipt(shop)
    link = url("receipt_detail", receipt)
    assert link in page(owner, url("order_detail", order))
    assert link in page(
        owner, reverse("suppliers:supplier_detail", args=[order.supplier.public_id])
    )
    item_page = reverse("inventory:item_detail", args=[cement.public_id])
    assert link in page(owner, item_page)
    assert link in page(staff, item_page)
    log = page(owner, reverse("businesses:activity"), area="receipt")
    assert f"Received goods: {receipt.number}" in log
