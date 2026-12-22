"""Purchase order rules: drafts, totals and GST, numbers, approval, revisions,
cancel and close short (Phase 4 step 3)."""

from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django_scopes import scope

from apps.businesses import audit, services
from apps.businesses.models import AuditEvent
from apps.businesses.numbering import business_today, financial_year
from apps.businesses.tests.factories import make_business
from apps.gst.tax import TaxMode
from apps.inventory import catalogue
from apps.inventory.tests.factories import main_location, make_item
from apps.purchasing import orders
from apps.purchasing.models import OrderStatus, PurchaseOrder, PurchaseOrderLine
from apps.purchasing.tests.factories import (
    gst_business,
    gst_supplier,
    line,
    make_order,
    rate,
    seed_gst_rates,
)
from apps.suppliers.models import Supplier
from apps.suppliers.tests.factories import make_supplier

pytestmark = pytest.mark.django_db


@pytest.fixture
def shop():
    return gst_business()


@pytest.fixture
def cement(shop):
    return make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))


@pytest.fixture
def wire(shop):
    return make_item(shop, "GI wire", unit_key="kg", gst_rate=rate(5), hsn_code="7217")


def _lines(order):
    with scope(business=order.business):
        return list(order.lines.all())


# --- Totals and GST -------------------------------------------------------------------------


def test_same_state_order_has_cgst_and_sgst(shop, cement, wire):
    supplier = gst_supplier(shop, state="24")
    order = make_order(shop, supplier, [line(cement, "10", "372"), line(wire, "2.5", "96", "10")])
    assert order.tax_mode == TaxMode.SAME_STATE
    assert order.status == OrderStatus.DRAFT and order.number == ""
    # Cement 3720.00 at 18%: 334.80 + 334.80. Wire 240.00 - 24.00 = 216.00 at 5%: 5.40 + 5.40.
    assert (order.taxable, order.discount) == (D("3936.00"), D("24.00"))
    assert (order.cgst, order.sgst, order.igst) == (D("340.20"), D("340.20"), D("0.00"))
    assert order.grand_total == D("4616.00")  # 4616.40 rounded to the rupee
    assert order.round_off == D("-0.40")
    first, second = _lines(order)
    assert (first.description, first.gst_rate, first.total) == (
        "Cement OPC 53",
        D("18"),
        D("4389.60"),
    )
    assert (second.hsn_code, second.discount, second.taxable) == ("7217", D("24.00"), D("216.00"))


def test_other_state_supplier_means_igst(shop, cement):
    order = make_order(shop, gst_supplier(shop, state="27"), [line(cement, "10", "372")])
    assert order.tax_mode == TaxMode.OTHER_STATE
    assert (order.cgst, order.igst) == (D("0.00"), D("669.60"))


def test_delivery_location_in_another_state_decides(shop, cement):
    supplier = gst_supplier(shop, state="27")
    mumbai = catalogue.create_location(business=shop, by=None, name="Mumbai godown", state="27")
    order = orders.create_order(
        business=shop,
        by=None,
        supplier=supplier,
        deliver_to=mumbai,
        lines=[line(cement, "1", "100")],
    )
    assert order.tax_mode == TaxMode.SAME_STATE


def test_unregistered_supplier_or_business_charges_no_gst(shop, cement):
    order = make_order(shop, make_supplier(shop, name="Ravi Traders"), [line(cement, "1", "100")])
    assert (order.tax_mode, order.grand_total) == (TaxMode.NONE, D("100.00"))
    assert _lines(order)[0].gst_rate == D("18")  # the item's rate is kept, not charged
    plain = make_business(name="Plain Shop")
    item = make_item(plain, "Cement", gst_rate=rate(18))
    order = make_order(plain, gst_supplier(plain), [line(item, "1", "100")])
    assert order.tax_mode == TaxMode.NONE


def test_round_off_can_be_turned_off(shop, cement, wire):
    services.set_purchase_rules(business=shop, by=None, round_off_totals=False)
    shop.refresh_from_db()
    order = make_order(
        shop, gst_supplier(shop), [line(cement, "10", "372"), line(wire, "2.5", "96", "10")]
    )
    assert (order.grand_total, order.round_off) == (D("4616.40"), D("0.00"))


def test_a_line_may_choose_another_gst_rate(shop, cement):
    order = make_order(shop, gst_supplier(shop), [line(cement, "1", "100", gst="5")])
    assert order.cgst == D("2.50")


@pytest.mark.parametrize(
    ("given", "field", "message"),
    [
        ({"quantity": "0"}, "quantity", "more than 0"),
        ({"quantity": "2.5"}, "quantity", "whole numbers"),
        ({"price": "-1"}, "rate", "0 or more"),
        ({"discount": "120"}, "discount_percent", "0 to 100%"),
        ({"gst": "12.5"}, "gst_rate", "Choose a GST rate"),
        ({"gst": "12"}, "gst_rate", "Choose a GST rate"),  # no longer used (GST 2.0)
    ],
)
def test_bad_lines_are_refused_with_the_line_and_field(shop, cement, given, field, message):
    values = {"quantity": "1", "price": "10", "discount": "0", "gst": None, **given}
    good = line(cement, "1", "10")
    bad = line(cement, values["quantity"], values["price"], values["discount"], values["gst"])
    with pytest.raises(orders.LineProblem) as problem:
        make_order(shop, gst_supplier(shop), [good, bad])
    assert (problem.value.index, problem.value.field) == (1, field)
    assert message in problem.value.message
    with scope(business=shop):
        assert not PurchaseOrder.objects.for_business(shop).exists()


def test_an_order_needs_a_line_and_the_business_own_things(shop, cement):
    supplier = gst_supplier(shop)
    with pytest.raises(ValidationError):
        make_order(shop, supplier, [])
    other = make_business(name="Other")
    with pytest.raises(orders.LineProblem):
        make_order(shop, supplier, [line(make_item(other, "Sand"), "1", "1")])
    with pytest.raises(ValidationError) as error:
        make_order(shop, make_supplier(other), [line(cement, "1", "1")])
    assert "supplier" in error.value.message_dict


def test_a_double_tap_makes_one_draft(shop, cement):
    import uuid

    from apps.businesses.idempotency import AlreadySaved

    key = uuid.uuid4()
    supplier = gst_supplier(shop)
    make_order(shop, supplier, [line(cement, "1", "1")], key=key)
    with pytest.raises(AlreadySaved):
        make_order(shop, supplier, [line(cement, "1", "1")], key=key)


def test_terms_and_language_come_from_the_business(shop, cement):
    services.set_purchase_rules(business=shop, by=None, po_terms="Delivery in 7 days.")
    shop.refresh_from_db()
    shop.default_language = "gu"
    shop.save()
    order = make_order(shop, gst_supplier(shop), [line(cement, "1", "1")])
    assert (order.terms, order.language) == ("Delivery in 7 days.", "gu")


def test_suggested_rate_is_the_last_placed_order_or_the_usual_price(shop):
    item = make_item(shop, "Sand", purchase_price=D("40"))
    assert orders.suggested_rate(shop, item) == D("40")
    draft = make_order(shop, gst_supplier(shop), [line(item, "1", "55")])
    assert orders.suggested_rate(shop, item) == D("40")  # drafts don't count
    orders.mark_sent(order=draft, by=None, can_approve=True)
    assert orders.suggested_rate(shop, item) == D("55")


# --- Numbers and sending --------------------------------------------------------------------


def test_sending_numbers_the_order_by_financial_year(shop, cement):
    services.set_purchase_rules(business=shop, by=None, po_prefix="SG")
    shop.refresh_from_db()
    first = make_order(shop, gst_supplier(shop), [line(cement, "1", "1")])
    second = make_order(shop, first.supplier, [line(cement, "1", "1")])
    orders.mark_sent(order=second, by=None, can_approve=True)
    orders.mark_sent(order=first, by=None, can_approve=True)
    second.refresh_from_db()
    first.refresh_from_db()
    year = financial_year(business_today(shop), shop.financial_year_start_month)
    assert (second.number, first.number) == (f"SG/{year}/0001", f"SG/{year}/0002")
    assert first.status == OrderStatus.SENT and first.sent_at is not None
    assert first.snapshot["supplier"]["name"] == "Mehta Steel"
    assert first.snapshot["totals"]["grand_total"] == str(first.grand_total)


def test_a_sent_order_keeps_what_was_sent_when_the_supplier_changes(shop, cement):
    from apps.suppliers import services as supplier_services

    order = make_order(shop, gst_supplier(shop), [line(cement, "1", "1")])
    orders.mark_sent(order=order, by=None, can_approve=True)
    supplier_services.update_supplier(supplier=order.supplier, by=None, name="Mehta Steel Co")
    order.refresh_from_db()
    assert order.snapshot["supplier"]["name"] == "Mehta Steel"


def test_a_draft_can_be_deleted_but_a_numbered_order_cannot(shop, cement):
    draft = make_order(shop, gst_supplier(shop), [line(cement, "1", "1")])
    orders.delete_draft(order=draft, by=None)
    with scope(business=shop):
        assert not PurchaseOrder.objects.for_business(shop).exists()
        assert not PurchaseOrderLine.objects.for_business(shop).exists()
        assert AuditEvent.objects.filter(action="order.deleted").exists()
    sent = make_order(shop, gst_supplier(shop, name="Other"), [line(cement, "1", "1")])
    orders.mark_sent(order=sent, by=None, can_approve=True)
    with pytest.raises(ValidationError):
        orders.delete_draft(order=sent, by=None)


# --- Approval -------------------------------------------------------------------------------


@pytest.fixture
def limit(shop):
    services.set_purchase_rules(business=shop, by=None, po_approval_limit=D("50000"))
    shop.refresh_from_db()
    return D("50000")


def test_big_orders_from_someone_who_cannot_approve_wait(shop, cement, limit):
    order = make_order(shop, gst_supplier(shop), [line(cement, "200", "372")])
    assert orders.needs_approval(order, can_approve=False)
    assert not orders.needs_approval(order, can_approve=True)
    with pytest.raises(ValidationError) as error:
        orders.mark_sent(order=order, by=None, can_approve=False)
    assert "need approval first" in error.value.messages[0]
    orders.submit_for_approval(order=order, by=None)
    order.refresh_from_db()
    assert order.status == OrderStatus.PENDING_APPROVAL and order.number
    orders.approve(order=order, by=None)
    orders.mark_sent(order=order, by=None, can_approve=False)
    order.refresh_from_db()
    assert order.status == OrderStatus.SENT and order.approved_at is not None


def test_small_orders_go_straight_out(shop, cement, limit):
    order = make_order(shop, gst_supplier(shop), [line(cement, "1", "372")])
    orders.mark_sent(order=order, by=None, can_approve=False)
    order.refresh_from_db()
    assert order.status == OrderStatus.SENT


def test_sent_back_goes_to_draft_with_the_reason_and_keeps_its_number(shop, cement, limit):
    order = make_order(shop, gst_supplier(shop), [line(cement, "200", "372")])
    orders.submit_for_approval(order=order, by=None)
    with pytest.raises(ValidationError):
        orders.send_back(order=order, by=None, reason="  ")
    orders.send_back(order=order, by=None, reason="Ask for a better rate")
    order.refresh_from_db()
    assert (order.status, order.status_reason) == (OrderStatus.DRAFT, "Ask for a better rate")
    assert order.number  # numbers are never given back
    with pytest.raises(ValidationError):
        orders.delete_draft(order=order, by=None)


def test_changing_an_approved_order_needs_approval_again(shop, cement, limit):
    order = make_order(shop, gst_supplier(shop), [line(cement, "200", "372")])
    orders.submit_for_approval(order=order, by=None)
    orders.approve(order=order, by=None)
    orders.change_order(order=order, by=None, lines=[line(cement, "201", "372")], can_approve=False)
    order.refresh_from_db()
    assert order.status == OrderStatus.DRAFT and order.approved_by is None


def test_a_second_approve_is_refused_plainly(shop, cement, limit):
    order = make_order(shop, gst_supplier(shop), [line(cement, "200", "372")])
    orders.submit_for_approval(order=order, by=None)
    orders.approve(order=order, by=None)
    with pytest.raises(ValidationError) as error:
        orders.approve(order=order, by=None)
    assert error.value.messages == ["This order isn't waiting for approval any more."]


def _fake_receipt(order, order_line, quantity):
    """Stands in for receiving goods (step 7): some of a line came."""
    with scope(business=order.business):
        PurchaseOrderLine.objects.filter(pk=order_line.pk).update(received=D(quantity))
        PurchaseOrder.objects.filter(pk=order.pk).update(status=OrderStatus.PARTLY_RECEIVED)


# --- Revisions ------------------------------------------------------------------------------


def _sent(shop, *lines_):
    with scope(business=shop):
        supplier = Supplier.objects.for_business(shop).first()
    order = make_order(shop, supplier or gst_supplier(shop), list(lines_))
    return orders.mark_sent(order=order, by=None, can_approve=True)


def test_changing_a_sent_order_makes_a_revision(shop, cement, wire):
    order = _sent(shop, line(cement, "10", "372"))
    before = order.snapshot
    with scope(business=shop):
        first = order.lines.get()
    revised = orders.change_order(
        order=order,
        by=None,
        lines=[
            orders.LineInput(item=cement, quantity=D("12"), rate=D("370"), line=first),
            line(wire, "5", "96"),
        ],
        can_approve=True,
        reason="Supplier's new rate",
    )
    assert revised.revision == 1 and revised.status == OrderStatus.SENT
    assert revised.snapshot["revision"] == 1 and len(revised.snapshot["lines"]) == 2
    with scope(business=shop):
        kept = revised.revisions.get()
        event = AuditEvent.objects.get(action="order.revised")
    assert (kept.revision, kept.reason, kept.snapshot) == (0, "Supplier's new rate", before)
    assert "Revision: 0 → 1" in audit.change_lines(event)


def test_a_revision_cannot_go_below_what_came(shop, cement, wire):
    order = _sent(shop, line(cement, "10", "372"), line(wire, "5", "96"))
    first, second = _lines(order)
    _fake_receipt(order, first, "4")
    first.refresh_from_db()
    with pytest.raises(orders.LineProblem) as problem:
        orders.change_order(
            order=order,
            by=None,
            lines=[orders.LineInput(item=cement, quantity=D("3"), rate=D("372"), line=first)],
            can_approve=True,
        )
    assert "4 bag already came" in problem.value.message
    with pytest.raises(ValidationError) as error:  # removing a line that has receipts
        orders.change_order(
            order=order,
            by=None,
            lines=[orders.LineInput(item=wire, quantity=D("5"), rate=D("96"), line=second)],
            can_approve=True,
        )
    assert "can't be taken off" in error.value.messages[0]
    # Down to what came, and the other line removed: the order is now received in full.
    revised = orders.change_order(
        order=order,
        by=None,
        lines=[orders.LineInput(item=cement, quantity=D("4"), rate=D("372"), line=first)],
        can_approve=True,
    )
    assert revised.status == OrderStatus.RECEIVED and revised.finished_at is not None


def test_a_revision_cannot_change_the_supplier(shop, cement):
    order = _sent(shop, line(cement, "1", "1"))
    with pytest.raises(ValidationError) as error:
        orders.change_order(
            order=order,
            by=None,
            lines=[line(cement, "1", "1")],
            can_approve=True,
            supplier=make_supplier(shop, name="Someone else"),
        )
    assert "supplier" in error.value.message_dict


def test_a_revision_over_the_limit_needs_an_approver(shop, cement, limit):
    order = _sent(shop, line(cement, "10", "372"))
    with pytest.raises(ValidationError) as error:
        orders.change_order(
            order=order, by=None, lines=[line(cement, "200", "372")], can_approve=False
        )
    assert "₹50,000.00" in error.value.messages[0]
    orders.change_order(order=order, by=None, lines=[line(cement, "200", "372")], can_approve=True)


# --- Cancel and close short -----------------------------------------------------------------


def test_cancel_needs_a_reason_and_nothing_received(shop, cement):
    order = _sent(shop, line(cement, "10", "372"))
    with pytest.raises(ValidationError):
        orders.cancel(order=order, by=None, reason="")
    orders.cancel(order=order, by=None, reason="Supplier out of stock")
    order.refresh_from_db()
    assert (order.status, order.status_reason) == (OrderStatus.CANCELLED, "Supplier out of stock")
    with pytest.raises(ValidationError):
        orders.change_order(order=order, by=None, lines=[line(cement, "1", "1")], can_approve=True)

    partly = _sent(shop, line(cement, "10", "372"))
    _fake_receipt(partly, _lines(partly)[0], "2")
    with pytest.raises(ValidationError) as error:
        orders.cancel(order=partly, by=None, reason="Too late")
    assert "Close it short instead" in error.value.messages[0]


def test_a_draft_never_sent_is_deleted_not_cancelled(shop, cement):
    draft = make_order(shop, gst_supplier(shop), [line(cement, "1", "1")])
    with pytest.raises(ValidationError) as error:
        orders.cancel(order=draft, by=None, reason="Not needed")
    assert error.value.messages == ["This draft was never sent. Delete it instead."]


def test_close_short_only_when_partly_received(shop, cement):
    order = _sent(shop, line(cement, "10", "372"))
    with pytest.raises(ValidationError):
        orders.close_short(order=order, by=None, reason="Rest not coming")
    _fake_receipt(order, _lines(order)[0], "3")
    orders.close_short(order=order, by=None, reason="Rest not coming")
    order.refresh_from_db()
    assert order.status == OrderStatus.CLOSED and order.finished_at is not None


def test_every_step_is_in_the_activity_log(shop, cement, limit):
    order = make_order(shop, gst_supplier(shop), [line(cement, "200", "372")])
    orders.submit_for_approval(order=order, by=None)
    orders.approve(order=order, by=None)
    orders.mark_sent(order=order, by=None, can_approve=False)
    orders.cancel(order=order, by=None, reason="Not needed")
    with scope(business=shop):
        actions = list(
            AuditEvent.objects.filter(action__startswith="order.")
            .order_by("id")
            .values_list("action", flat=True)
        )
    assert actions == [
        "order.created",
        "order.submitted",
        "order.approved",
        "order.sent",
        "order.cancelled",
    ]


def test_main_location_is_the_default_delivery(shop, cement):
    order = make_order(shop, gst_supplier(shop), [line(cement, "1", "1")])
    assert order.deliver_to == main_location(shop)


@pytest.mark.django_db(transaction=True)
def test_approve_and_cancel_at_once_leave_one_answer():
    from tests.concurrency import run_at_once

    seed_gst_rates()
    shop = gst_business()
    services.set_purchase_rules(business=shop, by=None, po_approval_limit=D("1"))
    shop.refresh_from_db()
    cement = make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))
    order = make_order(shop, gst_supplier(shop), [line(cement, "10", "372")])
    orders.submit_for_approval(order=order, by=None)
    outcomes = run_at_once(
        lambda: orders.approve(order=order, by=None),
        lambda: orders.cancel(order=order, by=None, reason="Not needed"),
    )
    order.refresh_from_db()
    if isinstance(outcomes[0], Exception):  # cancel won; approve saw it was cancelled
        assert isinstance(outcomes[0], ValidationError)
        assert order.status == OrderStatus.CANCELLED
    else:  # approve won; cancel of an approved order is still allowed
        assert order.status in (OrderStatus.APPROVED, OrderStatus.CANCELLED)
    with scope(business=shop):
        assert AuditEvent.objects.filter(
            action__in=("order.approved", "order.cancelled")
        ).count() == sum(not isinstance(o, Exception) for o in outcomes)
