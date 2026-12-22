"""Receiving goods (Phase 4 step 7): stock, the order, what it cost, undo, and two people
at once. The pages are in test_receive_pages.py."""

import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.core.files.storage import storages
from django_scopes import scope

from apps.businesses import services
from apps.businesses.idempotency import AlreadySaved
from apps.businesses.models import AuditEvent
from apps.businesses.numbering import business_today
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.core.uploads import Clean
from apps.inventory import catalogue, items, stock
from apps.inventory.management.commands.check_stock import find_mismatches
from apps.inventory.models import MovementKind, StockLevel, StockMovement
from apps.inventory.tests.factories import main_location, make_item, unit
from apps.purchasing import orders, receiving
from apps.purchasing.models import GoodsReceipt, OrderStatus, PurchaseOrder
from apps.purchasing.receiving import Details, OrderArrival, WalkInArrival
from apps.purchasing.tests.factories import (
    gst_business,
    gst_supplier,
    line,
    make_order,
    rate,
    seed_gst_rates,
)
from apps.suppliers.models import Supplier

pytestmark = pytest.mark.django_db

PHOTO = Clean(b"\xff\xd8 not really a photo", "jpg")


@pytest.fixture
def shop():
    return gst_business()


@pytest.fixture
def owner(shop):
    return make_member(shop, SystemRole.OWNER).user


@pytest.fixture
def cement(shop):
    return make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))


@pytest.fixture
def pipe(shop):
    return make_item(shop, "GI pipe 1 inch", unit_key="pcs", gst_rate=rate(18))


def supplier_of(shop, name="Mehta Steel"):
    with scope(business=shop):
        found = Supplier.objects.for_business(shop).filter(name=name).first()
    return found or gst_supplier(shop, name=name)


def sent(shop, *lines):
    order = make_order(shop, supplier_of(shop), list(lines))
    return orders.mark_sent(order=order, by=None, can_approve=True)


def lines_of(order):
    with scope(business=order.business):
        return list(order.lines.order_by("position"))


def receive(order, *quantities, **more):
    """Receive these quantities, for the order's lines in turn."""
    arrivals = [
        OrderArrival(each, D(quantity))
        for each, quantity in zip(lines_of(order), quantities, strict=False)
    ]
    more.setdefault("location", main_location(order.business))
    return receiving.receive_order(order=order, by=None, arrivals=arrivals, **more)


def in_stock(item) -> D:
    with scope(business=item.business):
        return sum(
            StockLevel.objects.filter(item=item).values_list("quantity", flat=True), start=D(0)
        )


def fresh(thing):
    with scope(business=thing.business):
        return type(thing).objects.get(pk=thing.pk)


def count(model, business) -> int:
    with scope(business=business):
        return model.objects.for_business(business).count()


# --- For an order ----------------------------------------------------------------------------


def test_part_now_and_the_rest_later(shop, cement, pipe):
    order = sent(shop, line(cement, "50", "372"), line(pipe, "10", "640"))
    year = order.number.split("/")[1]

    first = receive(order, "20", "0")
    assert first.number == f"GRN/{year}/0001"
    assert first.supplier == order.supplier
    order = fresh(order)
    assert order.status == OrderStatus.PARTLY_RECEIVED
    assert [each.received for each in lines_of(order)] == [20, 0]
    assert (in_stock(cement), in_stock(pipe)) == (20, 0)

    second = receive(order, "30", "10")
    assert second.number == f"GRN/{year}/0002"
    order = fresh(order)
    assert order.status == OrderStatus.RECEIVED
    assert order.finished_at is not None
    assert (in_stock(cement), in_stock(pipe)) == (50, 10)
    assert find_mismatches(shop) == []

    with pytest.raises(ValidationError, match="isn't waiting for goods"):
        receive(order, "1")


def test_the_ledger_points_back_to_the_receipt(shop, cement):
    receipt = receive(sent(shop, line(cement, "5", "372")), "5")
    with scope(business=shop):
        movement = StockMovement.objects.get(item=cement)
    assert movement.kind == MovementKind.PURCHASE_RECEIPT
    assert movement.note == receipt.number
    assert (movement.reference_type, movement.reference_id) == ("goods_receipt", receipt.public_id)


def test_the_cost_is_the_rate_less_discount_before_gst(shop, cement):
    """10 at 400 less 5% = 380 each into the average cost; the bill has 18% GST on top."""
    receipt = receive(sent(shop, line(cement, "10", "400", discount="5")), "10")
    assert fresh(cement).average_cost == D("380.00")
    assert receipt.worked_out == receipt.bill_amount == D("4484.00")

    # 10 more at 420: (10 x 380 + 10 x 420) / 20.
    receive(sent(shop, line(cement, "10", "420")), "10")
    assert fresh(cement).average_cost == D("400.00")


def test_receiving_it_all_at_once_comes_to_the_orders_total(shop, cement, pipe):
    order = sent(shop, line(cement, "7", "371.55", discount="2.5"), line(pipe, "3", "84.35"))
    assert receive(order, "7", "3").worked_out == order.grand_total


def test_the_bill_can_say_another_amount(shop, cement):
    details = Details(
        bill_number=" MS/114 ", bill_date=business_today(shop), bill_amount=D("4400"), notes="Hi"
    )
    receipt = receive(sent(shop, line(cement, "10", "372")), "10", details=details)
    assert (receipt.worked_out, receipt.bill_amount) == (D("4390.00"), D("4400"))
    assert (receipt.bill_number, receipt.notes) == ("MS/114", "Hi")


def test_more_than_ordered_is_refused(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    receive(order, "6")
    with pytest.raises(orders.LineProblem) as problem:
        receive(order, "5")
    assert problem.value.field == "quantity"
    assert problem.value.message == "Only 4 bag still due on this order."
    assert in_stock(cement) == 6
    assert count(GoodsReceipt, shop) == 1


def test_more_than_ordered_needs_the_setting_and_a_reason(shop, cement):
    services.set_purchase_rules(business=shop, by=None, allow_over_receiving=True)
    order = sent(shop, line(cement, "10", "372"))
    with pytest.raises(ValidationError) as error:
        receive(order, "12")
    assert "over_reason" in error.value.error_dict
    receipt = receive(order, "12", over_reason="They sent 2 extra")
    assert receipt.over_reason == "They sent 2 extra"
    order = fresh(order)
    assert order.status == OrderStatus.RECEIVED
    assert lines_of(order)[0].received == 12
    # A reason typed without need isn't kept.
    other = receive(sent(shop, line(cement, "1", "372")), "1", over_reason="Nothing")
    assert other.over_reason == ""


@pytest.mark.parametrize("status", ["draft", "cancelled", "closed"])
def test_only_a_sent_order_takes_goods(shop, cement, status):
    if status == "draft":
        order = make_order(shop, gst_supplier(shop), [line(cement, "10", "372")])
    else:
        order = sent(shop, line(cement, "10", "372"))
    if status == "cancelled":
        order = orders.cancel(order=order, by=None, reason="No")
    if status == "closed":
        receive(order, "1")
        order = orders.close_short(order=order, by=None, reason="No more")
    before = in_stock(cement)
    with pytest.raises(ValidationError, match="isn't waiting for goods"):
        receive(order, "1")
    assert in_stock(cement) == before


def test_mistakes_save_nothing(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    today = business_today(shop)
    far, tomorrow = today - timedelta(days=400), today + timedelta(days=1)
    other_place = main_location(make_business(name="Other"))
    for quantity, more in (
        ("0", {}),
        ("5", {"details": Details(received_date=tomorrow)}),
        ("5", {"details": Details(received_date=far)}),
        ("5", {"details": Details(bill_date=tomorrow)}),
        ("5", {"location": other_place}),
    ):
        with pytest.raises(ValidationError):
            receive(order, quantity, photo=PHOTO, **more)
    with pytest.raises(orders.LineProblem, match="whole numbers"):
        receive(order, "2.5", photo=PHOTO)
    with pytest.raises(orders.LineProblem):
        receive(order, "-1")
    assert count(GoodsReceipt, shop) == 0
    assert in_stock(cement) == 0
    # The photos of the refused receipts aren't left behind, and no number was used up.
    assert not storages["private"].exists(f"{shop.public_id}") or not any(
        storages["private"].listdir(f"{shop.public_id}/receipts")[1]
    )
    assert receive(order, "10").number.endswith("/0001")


def test_a_line_taken_off_the_order_meanwhile_is_refused(shop, cement, pipe):
    order = sent(shop, line(cement, "10", "372"), line(pipe, "10", "640"))
    stale = lines_of(order)
    keep = orders.LineInput(item=cement, quantity=D("10"), rate=D("372"), line=stale[0])
    orders.change_order(order=order, by=None, lines=[keep], can_approve=True)
    with pytest.raises(orders.LineProblem) as problem:
        receiving.receive_order(
            order=order,
            by=None,
            location=main_location(shop),
            arrivals=[OrderArrival(stale[0], D(1)), OrderArrival(stale[1], D(1))],
        )
    assert problem.value.index == 1
    assert in_stock(cement) == 0


def test_an_item_whose_unit_changed_after_ordering_is_refused(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    items.update_item(item=cement, by=None, unit=unit(shop, "kg"))
    with pytest.raises(orders.LineProblem, match="unit was changed"):
        receive(order, "10")


def test_goods_of_an_item_archived_since_are_still_counted(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    items.archive_item(item=cement, by=None)
    receive(order, "10")
    assert in_stock(cement) == 10


def test_an_archived_location_is_refused(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    godown = catalogue.create_location(business=shop, by=None, name="Godown")
    catalogue.archive_location(location=godown, by=None)
    with pytest.raises(ValidationError, match="archived"):
        receive(order, "10", location=godown)


def test_the_same_form_is_saved_once(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    key = uuid.uuid4()
    receive(order, "4", key=key)
    with pytest.raises(AlreadySaved):
        receive(order, "4", key=key, photo=PHOTO)
    assert in_stock(cement) == 4


def test_changing_an_items_details_leaves_its_average_cost_alone(shop, cement):
    """The item page was opened before the goods came, and is saved after."""
    receive(sent(shop, line(cement, "10", "372")), "10")
    assert cement.average_cost == 0  # what the open page still thinks
    items.update_item(item=cement, by=None, name="Cement OPC 53 grade", reorder_level=D(20))
    cement = fresh(cement)
    assert (cement.name, cement.average_cost) == ("Cement OPC 53 grade", D("372.00"))
    assert "grade" in cement.search_text


# --- Without an order ------------------------------------------------------------------------


def walk_in(shop, *arrivals, **more):
    more.setdefault("supplier", supplier_of(shop, "Rana Cement"))
    more.setdefault("location", main_location(shop))
    return receiving.receive_walk_in(business=shop, by=None, arrivals=list(arrivals), **more)


def test_goods_bought_without_an_order(shop, cement, pipe):
    receipt = walk_in(
        shop, WalkInArrival(cement, D("10"), D("372")), WalkInArrival(pipe, D("2"), D("640"))
    )
    assert receipt.order is None
    assert (in_stock(cement), in_stock(pipe)) == (10, 2)
    # 3,720 + 1,280 = 5,000, and 18% GST.
    assert receipt.bill_amount == D("5900.00")
    assert fresh(cement).average_cost == D("372.00")
    assert find_mismatches(shop) == []


def test_without_rates_the_cost_and_the_amount_are_unknown(shop, cement, pipe):
    """What a staff member's walk-in receipt looks like: they don't see prices."""
    stock.opening_stock(
        business=shop,
        by=None,
        item=cement,
        location=main_location(shop),
        quantity=D(10),
        unit_cost=D(300),
    )
    receipt = walk_in(shop, WalkInArrival(cement, D("10")), WalkInArrival(pipe, D("2"), D("640")))
    assert (receipt.worked_out, receipt.bill_amount) == (None, None)
    assert fresh(cement).average_cost == D("300.00")
    assert in_stock(cement) == 20


def test_walk_in_mistakes(shop, cement):
    other = make_business(name="Other")
    archived = make_item(shop, "Old tile", unit_key="pcs")
    items.archive_item(item=archived, by=None)
    for arrivals in (
        [WalkInArrival(make_item(other, "Theirs"), D(1))],
        [WalkInArrival(archived, D(1))],
        [WalkInArrival(cement, D(0))],
        [WalkInArrival(cement, D(1), D(-1))],
    ):
        with pytest.raises(orders.LineProblem):
            walk_in(shop, *arrivals)
    with pytest.raises(ValidationError):
        walk_in(shop)
    with pytest.raises(ValidationError):
        walk_in(shop, WalkInArrival(cement, D(1)), supplier=gst_supplier(other))
    assert count(GoodsReceipt, shop) == 0


# --- The bill --------------------------------------------------------------------------------


def _files(shop) -> list[str]:
    return storages["private"].listdir(f"{shop.public_id}/receipts")[1]


def test_the_bill_can_come_later(shop, cement, django_capture_on_commit_callbacks):
    receipt = walk_in(shop, WalkInArrival(cement, D("10")), photo=PHOTO)
    assert len(_files(shop)) == 1
    before = receipt.bill_file.name
    with django_capture_on_commit_callbacks(execute=True):
        receipt = receiving.change_bill(
            receipt=receipt,
            by=None,
            bill_number="R-9",
            bill_date=business_today(shop),
            notes="",
            bill_amount=D("4100"),
            photo=Clean(b"%PDF-1.7", "pdf"),
        )
    assert (receipt.bill_number, receipt.bill_amount) == ("R-9", D("4100"))
    assert receipt.bill_file.name != before
    assert _files(shop) == [receipt.bill_file.name.rsplit("/", 1)[-1]]  # the old one is gone
    assert in_stock(cement) == 10


def test_someone_who_cant_see_the_amount_leaves_it_as_it_is(shop, cement):
    receipt = walk_in(shop, WalkInArrival(cement, D("1"), D("100")))
    same = {"receipt": receipt, "by": None, "bill_date": None, "notes": ""}
    changed = receiving.change_bill(**same, bill_number="1")
    assert changed.bill_amount == D("118.00")
    changed = receiving.change_bill(**same, bill_number="1", bill_amount=D("120"))
    assert changed.bill_amount == D("120")
    changed = receiving.change_bill(**same, bill_number="1", bill_amount=None)
    assert changed.bill_amount == D("118.00")  # emptied: back to the worked-out amount


def test_the_same_bill_number_twice_is_noticed(shop, cement):
    first = walk_in(shop, WalkInArrival(cement, D(1)), details=Details(bill_number="A-1"))
    assert receiving.same_bill(first) is None
    again = walk_in(shop, WalkInArrival(cement, D(1)), details=Details(bill_number="a-1"))
    assert receiving.same_bill(again) == first
    receiving.undo_receipt(receipt=first, by=None, reason="Twice")
    assert receiving.same_bill(again) is None


# --- Undo ------------------------------------------------------------------------------------


def test_undo_puts_everything_back(shop, cement, pipe, owner):
    stock.opening_stock(
        business=shop,
        by=None,
        item=cement,
        location=main_location(shop),
        quantity=D(10),
        unit_cost=D(300),
    )
    order = sent(shop, line(cement, "10", "400"), line(pipe, "5", "640"))
    receipt = receive(order, "10", "5")
    assert fresh(cement).average_cost == D("350.00")
    assert fresh(order).status == OrderStatus.RECEIVED

    undone = receiving.undo_receipt(receipt=receipt, by=owner, reason="Wrong order")
    assert undone.is_undone
    assert (undone.undone_by, undone.undo_reason) == (owner, "Wrong order")
    order = fresh(order)
    assert order.status == OrderStatus.SENT
    assert order.finished_at is None
    assert [each.received for each in lines_of(order)] == [0, 0]
    assert (in_stock(cement), in_stock(pipe)) == (10, 0)
    assert fresh(cement).average_cost == D("300.00")
    assert find_mismatches(shop) == []
    with scope(business=shop):
        assert StockMovement.objects.filter(kind=MovementKind.REVERSAL).count() == 2

    with pytest.raises(ValidationError, match="already been undone"):
        receiving.undo_receipt(receipt=receipt, by=owner, reason="Again")
    with pytest.raises(ValidationError, match="was undone"):
        receiving.change_bill(receipt=receipt, by=owner, bill_number="", bill_date=None, notes="")
    # The goods can be received again, properly, and the freed line can be taken off.
    assert receive(order, "0", "5").number.endswith("/0002")


def test_undo_one_of_two_leaves_the_other(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    first, _second = receive(order, "4"), receive(order, "6")
    receiving.undo_receipt(receipt=first, by=None, reason="Typed twice")
    order = fresh(order)
    assert order.status == OrderStatus.PARTLY_RECEIVED
    assert lines_of(order)[0].received == 6


def test_undo_opens_an_order_that_was_closed_short(shop, cement):
    order = sent(shop, line(cement, "10", "372"))
    receipt = receive(order, "4")
    orders.close_short(order=order, by=None, reason="No more stock")
    receiving.undo_receipt(receipt=receipt, by=None, reason="It was another order")
    order = fresh(order)
    assert (order.status, order.status_reason) == (OrderStatus.SENT, "")


def test_undo_is_refused_once_the_goods_are_used(shop, cement, pipe):
    order = sent(shop, line(cement, "10", "372"), line(pipe, "5", "640"))
    receipt = receive(order, "10", "5")
    stock.stock_out(
        business=shop,
        by=None,
        item=pipe,
        location=main_location(shop),
        quantity=D(3),
        reason=MovementKind.STOCK_OUT_USED,
    )
    with pytest.raises(ValidationError) as error:
        receiving.undo_receipt(receipt=receipt, by=None, reason="Wrong")
    assert "GI pipe 1 inch: Only 2 pcs in stock" in error.value.messages[0]
    assert not fresh(receipt).is_undone
    assert (in_stock(cement), in_stock(pipe)) == (10, 2)
    assert fresh(order).status == OrderStatus.RECEIVED


def test_a_line_can_leave_the_order_after_its_receipt_is_undone(shop, cement, pipe):
    order = sent(shop, line(cement, "10", "372"), line(pipe, "5", "640"))
    receipt = receive(order, "0", "5")
    receiving.undo_receipt(receipt=receipt, by=None, reason="Wrong item")
    first = lines_of(order)[0]
    keep = orders.LineInput(item=cement, quantity=D("10"), rate=D("372"), line=first)
    orders.change_order(order=order, by=None, lines=[keep], can_approve=True)
    with scope(business=shop):
        kept = receipt.lines.get()
    assert (kept.order_line_id, kept.description) == (None, "GI pipe 1 inch")


def test_a_receipts_stock_entry_cant_be_undone_alone(shop, cement):
    receive(sent(shop, line(cement, "5", "372")), "5")
    with scope(business=shop):
        movement = StockMovement.objects.get(item=cement)
    with pytest.raises(ValidationError, match="from the receipt"):
        stock.undo(business=shop, by=None, movement=movement)


def test_the_activity_log_has_one_entry_for_each_step(shop, cement, owner):
    receipt = receive(sent(shop, line(cement, "5", "372")), "5")
    receiving.change_bill(receipt=receipt, by=owner, bill_number="7", bill_date=None, notes="")
    receiving.undo_receipt(receipt=receipt, by=owner, reason="Wrong")
    with scope(business=shop):
        actions = list(
            AuditEvent.objects.for_business(shop)
            .filter(target_id=receipt.public_id)
            .order_by("id")
            .values_list("action", flat=True)
        )
        assert not AuditEvent.objects.filter(action__startswith="stock.").exists()
    assert actions == ["receipt.created", "receipt.bill_changed", "receipt.undone"]


# --- Two people at once ----------------------------------------------------------------------


@pytest.fixture
def busy_shop(transactional_db):
    seed_gst_rates()
    shop = gst_business()
    cement = make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))
    return shop, cement


def _split(outcomes):
    saved = [o for o in outcomes if not isinstance(o, Exception)]
    return saved, [o for o in outcomes if isinstance(o, Exception)]


@pytest.mark.django_db(transaction=True)
def test_two_receipts_for_the_last_five_bags(busy_shop):
    from tests.concurrency import run_at_once

    shop, cement = busy_shop
    order = sent(shop, line(cement, "5", "372"))
    saved, refused = _split(run_at_once(lambda: receive(order, "5"), lambda: receive(order, "5")))
    assert len(saved) == 1
    assert isinstance(refused[0], ValidationError)
    assert in_stock(cement) == 5
    assert lines_of(order)[0].received == 5
    assert find_mismatches(shop) == []


@pytest.mark.django_db(transaction=True)
def test_a_double_tap_saves_once(busy_shop):
    from tests.concurrency import run_at_once

    shop, cement = busy_shop
    order = sent(shop, line(cement, "50", "372"))
    key = uuid.uuid4()
    outcomes = run_at_once(*[lambda: receive(order, "5", key=key)] * 3)
    saved, refused = _split(outcomes)
    assert len(saved) == 1
    assert all(isinstance(each, AlreadySaved) for each in refused), refused
    assert in_stock(cement) == 5


@pytest.mark.django_db(transaction=True)
def test_receive_and_cancel_at_once_leave_one_answer(busy_shop):
    from tests.concurrency import run_at_once

    shop, cement = busy_shop
    order = sent(shop, line(cement, "5", "372"))
    outcomes = run_at_once(
        lambda: receive(order, "5"), lambda: orders.cancel(order=order, by=None, reason="Late")
    )
    saved, refused = _split(outcomes)
    assert len(saved) == 1
    assert isinstance(refused[0], ValidationError)
    with scope(business=shop):
        status = PurchaseOrder.objects.get(pk=order.pk).status
    assert (status, in_stock(cement)) in (
        (OrderStatus.RECEIVED, 5),
        (OrderStatus.CANCELLED, 0),
    )


@pytest.mark.django_db(transaction=True)
def test_different_orders_for_the_same_items_dont_block_each_other_for_good(busy_shop):
    """The same two items, in opposite order on the two orders: no deadlock, and the
    stock of both adds up."""
    from tests.concurrency import run_at_once

    shop, cement = busy_shop
    pipe = make_item(shop, "GI pipe 1 inch", unit_key="pcs", gst_rate=rate(18))
    supplier = gst_supplier(shop)
    placed = [
        orders.mark_sent(order=make_order(shop, supplier, lines), by=None, can_approve=True)
        for lines in (
            [line(cement, "5", "372"), line(pipe, "5", "640")],
            [line(pipe, "7", "640"), line(cement, "7", "372")],
        )
    ]
    outcomes = run_at_once(
        lambda: receive(placed[0], "5", "5"), lambda: receive(placed[1], "7", "7")
    )
    assert _split(outcomes)[1] == []
    assert len({each.number for each in outcomes}) == 2
    assert (in_stock(cement), in_stock(pipe)) == (12, 12)


@pytest.mark.django_db(transaction=True)
def test_undo_twice_at_once(busy_shop):
    from tests.concurrency import run_at_once

    shop, cement = busy_shop
    receipt = receive(sent(shop, line(cement, "5", "372")), "5")
    outcomes = run_at_once(
        *[lambda: receiving.undo_receipt(receipt=receipt, by=None, reason="Wrong")] * 2
    )
    saved, refused = _split(outcomes)
    assert len(saved) == 1
    assert isinstance(refused[0], ValidationError)
    assert in_stock(cement) == 0
