"""Two or more people changing the same stock at the same moment (brief Section 15).

Each test starts the actions together in threads, each with its own database
connection and transaction (tests/concurrency.py), against real PostgreSQL.
"""

import uuid
from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django_scopes import scope

from apps.businesses.idempotency import AlreadySaved
from apps.inventory import stock
from apps.inventory.management.commands.check_stock import find_mismatches
from apps.inventory.models import Item, Location, MovementKind, StockLevel, StockMovement
from apps.inventory.tests.factories import main_location, make_item
from tests.concurrency import run_at_once

pytestmark = pytest.mark.django_db(transaction=True)


def _in(business, item, location, quantity, unit_cost=None, key=None):
    return lambda: stock.stock_in(
        business=business, by=None, item=item, location=location, quantity=D(quantity),
        unit_cost=unit_cost, key=key,
    )  # fmt: skip


def _out(business, item, location, quantity):
    return lambda: stock.stock_out(
        business=business, by=None, item=item, location=location, quantity=D(quantity),
        reason=MovementKind.STOCK_OUT_USED,
    )  # fmt: skip


def _level(business, item, location):
    with scope(business=business):
        return StockLevel.objects.get(item=item, location=location).quantity


def test_two_stock_outs_that_together_exceed_stock(business):
    item, main = make_item(business, "Cement", unit_key="bag"), main_location(business)
    stock.stock_in(business=business, by=None, item=item, location=main, quantity=D(10))
    outcomes = run_at_once(_out(business, item, main, 7), _out(business, item, main, 7))
    assert sum(isinstance(o, stock.Posting) for o in outcomes) == 1
    assert sum(isinstance(o, ValidationError) for o in outcomes) == 1
    assert _level(business, item, main) == D(3)
    assert find_mismatches(business) == []


def test_many_stock_ins_at_once_all_count(business):
    item, main = make_item(business, "Cement", unit_key="bag"), main_location(business)
    run_at_once(*[_in(business, item, main, 1) for _ in range(6)])
    assert _level(business, item, main) == D(6)


def test_the_first_ever_entry_for_an_item_from_two_people(business):
    """Neither finds a StockLevel row; both try to make it. One row, both counted."""
    item, main = make_item(business, "Sand", unit_key="kg"), main_location(business)
    outcomes = run_at_once(_in(business, item, main, 2), _in(business, item, main, 3))
    assert all(isinstance(o, stock.Posting) for o in outcomes)
    with scope(business=business):
        assert StockLevel.objects.filter(item=item).count() == 1
    assert _level(business, item, main) == D(5)


def test_transfers_in_opposite_directions_do_not_deadlock(business):
    item, main = make_item(business, "Paint", unit_key="litre"), main_location(business)
    with scope(business=business):
        godown = Location.objects.create(business=business, name="Godown")
    for place in (main, godown):
        stock.stock_in(business=business, by=None, item=item, location=place, quantity=D(20))

    def move(source, target):
        return lambda: stock.transfer(
            business=business, by=None, item=item, from_location=source, to_location=target,
            quantity=D(5),
        )  # fmt: skip

    outcomes = run_at_once(*[move(main, godown), move(godown, main)] * 3)
    assert all(isinstance(o, stock.Posting) for o in outcomes), outcomes
    assert (_level(business, item, main), _level(business, item, godown)) == (D(20), D(20))


def test_two_stock_ins_with_costs_at_two_locations_keep_the_average_right(business):
    """The item row lock: without it, both would read 'nothing in stock' and one
    average would overwrite the other."""
    item, main = make_item(business, "Wire", unit_key="metre"), main_location(business)
    with scope(business=business):
        godown = Location.objects.create(business=business, name="Godown")
    run_at_once(
        _in(business, item, main, 10, D(30)),
        _in(business, item, godown, 30, D(50)),
    )
    with scope(business=business):
        assert Item.objects.get(pk=item.pk).average_cost == D("45.00")  # 1800 / 40


def test_a_double_tap_at_the_same_moment_saves_once(business):
    item, main = make_item(business, "Nails", unit_key="kg"), main_location(business)
    key = uuid.uuid4()
    outcomes = run_at_once(
        _in(business, item, main, 4, key=key), _in(business, item, main, 4, key=key)
    )
    assert sorted(type(o).__name__ for o in outcomes) == ["AlreadySaved", "Posting"]
    assert any(isinstance(o, AlreadySaved) for o in outcomes)
    assert _level(business, item, main) == D(4)
    with scope(business=business):
        assert StockMovement.objects.filter(item=item).count() == 1


def test_confirming_an_import_twice_at_the_same_moment_adds_once(business):
    """Two taps on "Add 2 items" arrive together: the job row lock makes the second wait,
    then find the job already done."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.inventory import importing

    upload = SimpleUploadedFile("items.csv", b"Item name,Unit,In stock now\nRice,kg,5\nDal,kg,3\n")
    job = importing.create_job(business=business, by=None, kind="items", upload=upload)

    def confirm():
        return importing.confirm(business=business, by=None, job=job).added_count

    outcomes = run_at_once(confirm, confirm)
    assert sorted(outcomes) == [2, 2]  # both see the finished job; it ran once
    with scope(business=business):
        assert Item.objects.filter(business=business).count() == 2
        assert StockMovement.objects.filter(business=business).count() == 2
    assert find_mismatches(business) == []
