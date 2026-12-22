"""The stock service (apps/inventory/stock.py): balances, the ledger, average cost,
negative stock, counts, transfers, undo, double submits and check_stock."""

import random
import uuid
from decimal import Decimal as D
from io import StringIO

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django_scopes import scope

from apps.businesses.idempotency import AlreadySaved
from apps.businesses.models import AuditEvent
from apps.businesses.tests.factories import make_business
from apps.inventory import items, stock
from apps.inventory.management.commands.check_stock import find_mismatches
from apps.inventory.models import Item, Location, MovementKind, StockLevel, StockMovement
from apps.inventory.tests.factories import main_location, make_item

pytestmark = pytest.mark.django_db


@pytest.fixture
def main(business):
    return main_location(business)


@pytest.fixture
def godown(business):
    with scope(business=business):
        return Location.objects.create(business=business, name="Godown")


@pytest.fixture
def pipe(business):
    return make_item(business, "PVC pipe")  # counted in pieces


@pytest.fixture
def rice(business):
    return make_item(business, "Rice", unit_key="kg")


def level(item, location) -> D:
    with scope(business=item.business):
        row = StockLevel.objects.filter(item=item, location=location).first()
        return row.quantity if row else D(0)


def cost(item) -> D:
    with scope(business=item.business):
        return Item.objects.get(pk=item.pk).average_cost


def ledger(item):
    with scope(business=item.business):
        return list(StockMovement.objects.filter(item=item).order_by("id"))


def put_in(item, location, quantity, unit_cost=None, **kw):
    return stock.stock_in(
        business=item.business,
        by=None,
        item=item,
        location=location,
        quantity=D(quantity),
        unit_cost=None if unit_cost is None else D(unit_cost),
        **kw,
    )


def take_out(item, location, quantity, reason=MovementKind.STOCK_OUT_USED, **kw):
    return stock.stock_out(
        business=item.business, by=None, item=item, location=location, quantity=D(quantity),
        reason=reason, **kw,
    )  # fmt: skip


# --- Balances and the ledger -----------------------------------------------------------


def test_stock_in_and_out_move_the_balance_and_write_the_ledger(pipe, main):
    put_in(pipe, main, "10", note="From the market")
    take_out(pipe, main, "3", reason=MovementKind.STOCK_OUT_SOLD)
    assert level(pipe, main) == D(7)
    rows = [(m.kind, m.quantity, m.balance_after, m.note) for m in ledger(pipe)]
    assert rows == [
        (MovementKind.STOCK_IN_OTHER, D(10), D(10), "From the market"),
        (MovementKind.STOCK_OUT_SOLD, D(-3), D(7), ""),
    ]


def test_each_action_writes_one_activity_entry(business, pipe, main):
    put_in(pipe, main, "10")
    with scope(business=business):
        event = AuditEvent.objects.filter(action="stock.in").get()
    assert event.target_label == "PVC pipe"
    assert event.changes == {"quantity": [None, "10 pcs"]}


@pytest.mark.parametrize("quantity", ["0", "-2", "1.0005"])
def test_quantities_must_be_positive_with_three_decimals_at_most(rice, main, quantity):
    with pytest.raises(ValidationError) as error:
        put_in(rice, main, quantity)
    assert "quantity" in error.value.message_dict


def test_counted_units_take_whole_numbers_only(pipe, rice, main):
    with pytest.raises(ValidationError, match="whole numbers"):
        put_in(pipe, main, "2.5")
    put_in(pipe, main, "2.000")  # a whole number written with decimals is fine
    put_in(rice, main, "2.5")
    assert (level(pipe, main), level(rice, main)) == (D(2), D("2.5"))


def test_a_float_is_refused(rice, main):
    with pytest.raises(TypeError):
        stock.stock_in(business=rice.business, by=None, item=rice, location=main, quantity=2.5)


def test_stock_out_needs_a_reason_from_the_list(pipe, main):
    put_in(pipe, main, "5")
    with pytest.raises(ValidationError) as error:
        take_out(pipe, main, "1", reason=MovementKind.STOCK_IN_OTHER)
    assert "reason" in error.value.message_dict


# --- Negative stock --------------------------------------------------------------------


def test_stock_cannot_go_below_zero_by_default(rice, main):
    put_in(rice, main, "3")
    with pytest.raises(ValidationError) as error:
        take_out(rice, main, "5")
    assert error.value.messages == [
        "Only 3 kg in stock. Record a Stock In first, or ask the owner to allow negative "
        "stock in Settings."
    ]
    assert level(rice, main) == D(3)
    assert len(ledger(rice)) == 1  # nothing half-saved


def test_the_message_names_the_location_when_there_are_several(rice, main, godown):
    put_in(rice, godown, "3")
    with pytest.raises(ValidationError, match="Only 0 kg in stock at Main"):
        take_out(rice, main, "1")


def test_the_business_can_allow_negative_stock(business, rice, main):
    business.allow_negative_stock = True
    business.save()
    take_out(rice, main, "2")
    assert level(rice, main) == D(-2)


# --- Average cost (D-039) ---------------------------------------------------------------


def test_average_cost_is_weighted_by_quantity(rice, main):
    put_in(rice, main, "10", "50")
    assert cost(rice) == D("50.00")
    put_in(rice, main, "30", "70")  # (10 * 50 + 30 * 70) / 40 = 65
    assert cost(rice) == D("65.00")


def test_average_cost_rounds_half_up(rice, main):
    put_in(rice, main, "1", "1.00")
    put_in(rice, main, "1", "1.01")  # 1.005 → 1.01 (banker's rounding would give 1.00)
    assert cost(rice) == D("1.01")


def test_stock_out_keeps_the_average_and_records_it_as_its_cost(rice, main):
    put_in(rice, main, "10", "40")
    take_out(rice, main, "4")
    assert cost(rice) == D("40.00")
    assert ledger(rice)[-1].unit_cost == D("40.00")


def test_stock_in_without_a_cost_leaves_the_average(rice, main):
    put_in(rice, main, "10", "40")
    put_in(rice, main, "10")
    assert cost(rice) == D("40.00")
    assert ledger(rice)[-1].unit_cost is None


def test_with_nothing_in_stock_the_new_cost_is_the_average(business, rice, main):
    put_in(rice, main, "10", "40")
    take_out(rice, main, "10")
    put_in(rice, main, "5", "60")  # the old 40 describes stock that is gone
    assert cost(rice) == D("60.00")
    business.allow_negative_stock = True
    business.save()
    take_out(rice, main, "8")  # now -3
    put_in(rice, main, "10", "55")
    assert cost(rice) == D("55.00")


def test_average_cost_is_per_item_across_locations(rice, main, godown):
    put_in(rice, main, "10", "40")
    put_in(rice, godown, "10", "60")
    assert cost(rice) == D("50.00")


def test_opening_stock_sets_the_cost(rice, main):
    stock.opening_stock(
        business=rice.business, by=None, item=rice, location=main, quantity=D(20), unit_cost=D(45)
    )
    assert (level(rice, main), cost(rice)) == (D(20), D("45.00"))
    assert ledger(rice)[0].kind == MovementKind.OPENING


def test_a_cost_below_zero_is_refused(rice, main):
    with pytest.raises(ValidationError) as error:
        put_in(rice, main, "1", "-5")
    assert "unit_cost" in error.value.message_dict


# --- Correct count ---------------------------------------------------------------------


def count(item, location, counted, expected=None, **kw):
    return stock.correct_count(
        business=item.business, by=None, item=item, location=location, counted=D(counted),
        expected=expected, **kw,
    )  # fmt: skip


def test_a_count_records_the_difference(rice, main):
    put_in(rice, main, "10", "40")
    count(rice, main, "7.5", expected=D(10), note="Bag torn")
    assert level(rice, main) == D("7.5")
    last = ledger(rice)[-1]
    assert (last.kind, last.quantity, last.note) == (
        MovementKind.COUNT_CORRECTION,
        D("-2.5"),
        "Bag torn",
    )
    assert cost(rice) == D("40.00")  # a count doesn't change the average


def test_a_count_can_add_stock(rice, main):
    put_in(rice, main, "10")
    count(rice, main, "12")
    assert level(rice, main) == D(12)


def test_a_count_that_matches_saves_nothing(rice, main):
    put_in(rice, main, "10")
    assert count(rice, main, "10") is None
    assert len(ledger(rice)) == 1


def test_a_count_against_an_old_figure_is_stopped(rice, main):
    put_in(rice, main, "10")
    take_out(rice, main, "2")  # someone else, while the count page was open
    with pytest.raises(stock.StockChanged) as error:
        count(rice, main, "7", expected=D(10))
    assert error.value.current == D(8)
    assert level(rice, main) == D(8)


def test_a_count_below_zero_is_refused(rice, main):
    with pytest.raises(ValidationError):
        count(rice, main, "-1")


# --- Transfers -------------------------------------------------------------------------


def move(item, source, target, quantity):
    return stock.transfer(
        business=item.business, by=None, item=item, from_location=source, to_location=target,
        quantity=D(quantity),
    )  # fmt: skip


def test_a_transfer_moves_stock_in_one_posting(business, rice, main, godown):
    put_in(rice, main, "10", "40")
    posting = move(rice, main, godown, "4")
    assert (level(rice, main), level(rice, godown)) == (D(6), D(4))
    kinds = [(m.kind, m.quantity, m.posting) for m in ledger(rice)[1:]]
    assert kinds == [
        (MovementKind.TRANSFER_OUT, D(-4), posting.id),
        (MovementKind.TRANSFER_IN, D(4), posting.id),
    ]
    assert cost(rice) == D("40.00")
    with scope(business=business):
        event = AuditEvent.objects.get(action="stock.transfer")
    assert event.changes["location"] == ["Main", "Godown"]


def test_a_transfer_needs_two_locations_and_enough_stock(rice, main, godown):
    put_in(rice, main, "3")
    with pytest.raises(ValidationError) as error:
        move(rice, main, main, "1")
    assert "to_location" in error.value.message_dict
    with pytest.raises(ValidationError, match="Only 3 kg in stock at Main"):
        move(rice, main, godown, "5")


# --- Undo -------------------------------------------------------------------------------


def undo(movement, **kw):
    return stock.undo(business=movement.business, by=None, movement=movement, **kw)


def test_undoing_a_stock_in_takes_it_back_out_at_its_cost(rice, main):
    put_in(rice, main, "10", "40")
    entry = put_in(rice, main, "10", "60").movements[0]
    assert cost(rice) == D("50.00")
    undo(entry)
    assert (level(rice, main), cost(rice)) == (D(10), D("40.00"))
    last = ledger(rice)[-1]
    assert (last.kind, last.quantity, last.reverses_id) == (MovementKind.REVERSAL, D(-10), entry.pk)


def test_undoing_a_stock_out_puts_it_back(rice, main):
    put_in(rice, main, "10", "40")
    entry = take_out(rice, main, "4").movements[0]
    undo(entry)
    assert (level(rice, main), cost(rice)) == (D(10), D("40.00"))


def test_undoing_a_transfer_undoes_both_rows(rice, main, godown):
    put_in(rice, main, "10", "40")
    posting = move(rice, main, godown, "4")
    undo(posting.movements[1])  # either row undoes the whole transfer
    assert (level(rice, main), level(rice, godown), cost(rice)) == (D(10), D(0), D("40.00"))


def test_an_entry_is_undone_once(rice, main):
    entry = put_in(rice, main, "10").movements[0]
    reversal = undo(entry).movements[0]
    with pytest.raises(ValidationError, match="already been undone"):
        undo(entry)
    with pytest.raises(ValidationError, match="can't be undone"):
        undo(reversal)


def test_undo_respects_negative_stock(rice, main):
    entry = put_in(rice, main, "10").movements[0]
    take_out(rice, main, "8")
    with pytest.raises(ValidationError, match="Only 2 kg in stock"):
        undo(entry)


def test_undo_works_on_an_archived_item(business, rice, main):
    entry = put_in(rice, main, "10").movements[0]
    items.archive_item(item=rice, by=None)
    undo(entry)
    assert level(rice, main) == D(0)


# --- Belonging, archived things ---------------------------------------------------------


def test_items_and_locations_of_another_business_are_refused(business, rice, main):
    other = make_business(name="Other")
    with pytest.raises(ValidationError, match="from this business"):
        stock.stock_in(business=other, by=None, item=rice, location=main, quantity=D(1))
    with pytest.raises(ValidationError, match="from this business"):
        put_in(rice, main_location(other), "1")


def test_archived_items_and_locations_are_refused(business, rice, main, godown):
    godown.is_archived = True
    godown.save()
    with pytest.raises(ValidationError, match="location is archived"):
        put_in(rice, godown, "1")
    items.archive_item(item=rice, by=None)
    with pytest.raises(ValidationError, match="Restore it"):
        put_in(rice, main, "1")


def test_undo_of_another_business_entry_is_refused(rice, main):
    entry = put_in(rice, main, "1").movements[0]
    with pytest.raises(ValidationError):
        stock.undo(business=make_business(name="Other"), by=None, movement=entry)


# --- Double submit (D-011) --------------------------------------------------------------


def test_the_same_form_saves_once(rice, main):
    key = uuid.uuid4()
    put_in(rice, main, "5", key=key)
    with pytest.raises(AlreadySaved):
        put_in(rice, main, "5", key=key)
    assert level(rice, main) == D(5)


def test_a_double_tapped_count_reads_already_saved(rice, main):
    put_in(rice, main, "10")
    key = uuid.uuid4()
    count(rice, main, "7", expected=D(10), key=key)
    with pytest.raises(AlreadySaved):
        count(rice, main, "7", expected=D(10), key=key)


# --- check_stock ------------------------------------------------------------------------


def test_check_stock_finds_nothing_after_normal_use(rice, main):
    put_in(rice, main, "10")
    out = StringIO()
    call_command("check_stock", stdout=out)
    assert "All stock balances match" in out.getvalue()


def test_check_stock_reports_and_repairs_a_wrong_balance(business, rice, main):
    put_in(rice, main, "10")
    with scope(business=business):
        StockLevel.objects.filter(item=rice).update(quantity=D(99))  # a bug, or a hand edit
    out = StringIO()
    call_command("check_stock", stdout=out)
    assert "balance 99.000, ledger 10.000" in out.getvalue()
    call_command("check_stock", "--fix", stdout=StringIO())
    assert level(rice, main) == D(10)
    with scope(business=business):
        assert AuditEvent.objects.filter(action="stock.repaired").count() == 1
    assert find_mismatches(business) == []


# --- A long random sequence --------------------------------------------------------------


def test_a_random_day_of_work_keeps_ledger_and_balances_in_step(business, main, godown):
    """300 random actions; afterwards every balance equals its ledger, each movement's
    balance_after follows from the one before, and the average cost is never negative."""
    business.allow_negative_stock = False
    chance = random.Random(20261222)
    goods = [make_item(business, f"Item {n}", unit_key="kg") for n in range(4)]
    places = [main, godown]
    entries = []
    for _ in range(300):
        item, place = chance.choice(goods), chance.choice(places)
        action = chance.choice(["in", "in", "out", "count", "move", "undo"])
        try:
            if action == "in":
                entries += put_in(
                    item, place, str(chance.randint(1, 20)), str(chance.randint(10, 90))
                ).movements
            elif action == "out":
                entries += take_out(item, place, str(chance.randint(1, 10))).movements
            elif action == "count":
                count(item, place, str(chance.randint(0, 30)))
            elif action == "move":
                move(item, place, places[1 - places.index(place)], str(chance.randint(1, 5)))
            elif entries:
                undo(chance.choice(entries))
        except ValidationError:
            pass  # refused (not enough stock, already undone): fine, nothing saved
    assert find_mismatches(business) == []
    for item in goods:
        assert cost(item) >= 0
        for place in places:
            balance = D(0)
            for movement in ledger(item):
                if movement.location_id == place.pk:
                    balance += movement.quantity
                    assert movement.balance_after == balance
            assert balance >= 0


def test_a_refused_entry_inside_another_transaction_leaves_its_key_unused(business):
    """Phase 4's receiving calls the stock service inside its own transaction. A refused
    entry must roll back to its savepoint, so the same form key can be used again."""
    from django.db import transaction

    from apps.businesses.models import SubmittedForm

    item = make_item(business)
    key = uuid.uuid4()
    with transaction.atomic():
        with pytest.raises(ValidationError):
            stock.stock_out(
                business=business,
                by=None,
                item=item,
                location=main_location(business),
                quantity=D(1),
                reason=MovementKind.STOCK_OUT_USED,
                key=key,
            )
        with scope(business=business):
            assert not SubmittedForm.objects.filter(key=key).exists()
