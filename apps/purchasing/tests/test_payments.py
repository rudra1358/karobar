"""Payments and what is owed (Phase 4 step 8): the sums, undo, an order's payment status, the
account line by line, and the pages."""

import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from django.urls import reverse
from django_scopes import scope

from apps.businesses.idempotency import AlreadySaved
from apps.businesses.numbering import business_today
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.inventory.tests.factories import main_location, make_item
from apps.purchasing import orders, payments, receiving
from apps.purchasing.models import SupplierPayment
from apps.purchasing.receiving import Details, OrderArrival, WalkInArrival
from apps.purchasing.tests.factories import gst_business, gst_supplier, line, make_order, rate
from apps.suppliers.models import Supplier

pytestmark = pytest.mark.django_db

DUES = reverse("purchasing:dues")
NEW = reverse("purchasing:payment_new")
LIST = reverse("purchasing:payment_list")


@pytest.fixture
def shop():
    return gst_business()


@pytest.fixture
def owner(shop):
    client = Client()
    client.force_login(make_member(shop, SystemRole.OWNER).user)
    return client


@pytest.fixture
def mehta(shop):
    return gst_supplier(shop, name="Mehta Steel", opening_balance=D("1000"))


@pytest.fixture
def cement(shop):
    return make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))


def bill(shop, supplier, item, amount, day=None):
    """Goods worth `amount` (None: the amount isn't known yet), without an order."""
    details = Details(
        bill_amount=None if amount is None else D(amount),
        received_date=day or business_today(shop),
    )
    return receiving.receive_walk_in(
        business=shop,
        by=None,
        supplier=supplier,
        location=main_location(shop),
        arrivals=[WalkInArrival(item, D(1))],
        details=details,
    )


def pay(supplier, amount, **more):
    more.setdefault("mode", "upi")
    return payments.record_payment(
        business=supplier.business, by=None, supplier=supplier, amount=D(amount), **more
    )


def due(supplier) -> D:
    return payments.supplier_money(supplier).due


def url(name, thing) -> str:
    return reverse(f"purchasing:{name}", args=[thing.public_id])


def page(client, address, **query) -> str:
    response = client.get(address, query)
    assert response.status_code == 200
    return response.content.decode()


# --- The sums --------------------------------------------------------------------------------


def test_due_is_opening_plus_bills_minus_payments(shop, mehta, cement):
    assert due(mehta) == D("1000.00")
    bill(shop, mehta, cement, "500.50")
    bill(shop, mehta, cement, "700")
    pay(mehta, "300")
    pay(mehta, "0.50")
    pay(mehta, "200")
    # Three payments and two bills: nothing is counted twice.
    money = payments.supplier_money(mehta)
    assert (money.billed, money.paid, money.due) == (D("1200.50"), D("500.50"), D("1700.00"))


def test_undone_receipts_and_payments_dont_count(shop, mehta, cement):
    receipt, payment = bill(shop, mehta, cement, "500"), pay(mehta, "300")
    receiving.undo_receipt(receipt=receipt, by=None, reason="Wrong")
    assert due(mehta) == D("700.00")
    payments.undo_payment(payment=payment, by=None, reason="Typed twice")
    assert due(mehta) == D("1000.00")
    with pytest.raises(ValidationError, match="already been undone"):
        payments.undo_payment(payment=payment, by=None, reason="Again")
    with pytest.raises(ValidationError):
        payments.undo_payment(payment=pay(mehta, "1"), by=None, reason=" ")


def test_a_receipt_without_an_amount_is_counted_separately(shop, mehta, cement):
    bill(shop, mehta, cement, None)
    money = payments.supplier_money(mehta)
    assert (money.due, money.no_amount) == (D("1000.00"), 1)


def test_an_advance_to_one_supplier_doesnt_pay_another(shop, mehta):
    rana = gst_supplier(shop, name="Rana Cement")
    pay(rana, "250")
    assert due(rana) == D("-250.00")
    assert payments.totals(shop) == {"owed": D("1000.00"), "advance": D("250.00")}
    assert payments.totals(make_business(name="Empty")) == {"owed": D(0), "advance": D(0)}


def test_mistakes_are_refused(shop, mehta, cement):
    today = business_today(shop)
    rana = gst_supplier(shop, name="Rana Cement")
    draft = make_order(shop, mehta, [line(cement, "1", "100")])
    theirs = orders.mark_sent(
        order=make_order(shop, rana, [line(cement, "1", "100")]), by=None, can_approve=True
    )
    for amount, more in (
        ("0", {}),
        ("-5", {}),
        ("5", {"mode": "gold"}),
        ("5", {"paid_date": today + timedelta(days=1)}),
        ("5", {"paid_date": today - timedelta(days=400)}),
        ("5", {"order": draft}),
        ("5", {"order": theirs}),
    ):
        with pytest.raises(ValidationError):
            pay(mehta, amount, **more)
    with pytest.raises(ValidationError):
        payments.record_payment(
            business=make_business(name="Other"), by=None, supplier=mehta, amount=D(5), mode="upi"
        )
    with scope(business=shop):
        assert not SupplierPayment.objects.for_business(shop).exists()


def test_the_same_form_is_saved_once(mehta):
    key = uuid.uuid4()
    pay(mehta, "100", key=key)
    with pytest.raises(AlreadySaved):
        pay(mehta, "100", key=key)
    assert due(mehta) == D("900.00")


def test_dues_for_many_suppliers_take_one_query(shop, mehta, cement, django_assert_num_queries):
    for number in range(5):
        supplier = gst_supplier(shop, name=f"Supplier {number}")
        bill(shop, supplier, cement, "100")
    with scope(business=shop), django_assert_num_queries(1):
        found = payments.with_due(Supplier.objects.for_business(shop), shop)
        assert sum(each.due for each in found) == D("1500.00")


# --- One order -------------------------------------------------------------------------------


def test_an_orders_payment_status_as_goods_and_money_move(shop, mehta, cement):
    order = make_order(shop, mehta, [line(cement, "10", "100")])  # 1,180 with GST
    order = orders.mark_sent(order=order, by=None, can_approve=True)

    def now():
        return payments.order_money(order).status

    def receive(quantity):
        with scope(business=shop):
            first = order.lines.get()
        return receiving.receive_order(
            order=order,
            by=None,
            location=main_location(shop),
            arrivals=[OrderArrival(first, D(quantity))],
        )

    assert now() == "none"
    advance = pay(mehta, "100", order=order)
    assert now() == "advance"
    payments.undo_payment(payment=advance, by=None, reason="Other order")
    receipt = receive("5")
    assert now() == "unpaid"
    pay(mehta, "590")
    assert now() == "unpaid"  # paid on account, not for this order
    pay(mehta, "500", order=order)
    assert now() == "part"
    assert payments.order_money(order).due == D("90.00")
    pay(mehta, "90", order=order)
    assert now() == "paid"
    receiving.undo_receipt(receipt=receipt, by=None, reason="Wrong")
    assert now() == "advance"


# --- The account -----------------------------------------------------------------------------


def test_the_account_adds_up_line_by_line(shop, mehta, cement):
    today = business_today(shop)
    bill(shop, mehta, cement, "500", day=today - timedelta(days=2))
    pay(mehta, "300", paid_date=today - timedelta(days=5))  # typed later, paid earlier
    unknown = bill(shop, mehta, cement, None, day=today - timedelta(days=1))
    wrong = pay(mehta, "9999")
    payments.undo_payment(payment=wrong, by=None, reason="Wrong")
    entries = payments.ledger(mehta)
    assert [(e.kind, e.change, e.balance, e.is_undone) for e in entries] == [
        ("payment", D("-9999.00"), D("1200.00"), True),
        ("receipt", None, D("1200.00"), False),
        ("receipt", D("500.00"), D("1200.00"), False),
        ("payment", D("-300.00"), D("700.00"), False),
        ("opening", D("1000.00"), D("1000.00"), False),
    ]
    assert entries[1].receipt == unknown
    assert entries[0].balance == due(mehta)


# --- Pages -----------------------------------------------------------------------------------


def form(shop, **more) -> dict:
    return {
        "form_key": str(uuid.uuid4()),
        "amount": "5,000",
        "paid_date": business_today(shop).isoformat(),
        "mode": "upi",
        **more,
    }


def test_record_a_payment_and_see_the_due_go_down(owner, shop, mehta, cement):
    bill(shop, mehta, cement, "9,000".replace(",", ""))
    assert "₹10,000.00" in page(owner, DUES)
    assert f"{NEW}?supplier={mehta.public_id}" in page(owner, NEW)
    address = f"{NEW}?supplier={mehta.public_id}"
    assert "₹10,000.00" in page(owner, address)
    data = form(shop, reference="UTR 4417")
    response = owner.post(address, data, follow=True)
    text = response.content.decode()
    assert "The payment is recorded." in text
    assert "Payment of ₹5,000.00" in text and "UTR 4417" in text
    assert "₹5,000.00" in page(owner, DUES)
    response = owner.post(address, data, follow=True)
    assert "This was already saved." in response.content.decode()
    assert due(mehta) == D("5000.00")
    text = page(owner, reverse("suppliers:supplier_list"))
    assert "₹5,000.00" in text
    assert "Recorded a payment: ₹5,000.00 · Mehta Steel" in page(
        owner, reverse("businesses:activity"), area="payment"
    )


def test_mistakes_show_on_the_form(owner, shop, mehta):
    address = f"{NEW}?supplier={mehta.public_id}"
    text = owner.post(address, form(shop, amount="", mode="")).content.decode()
    assert "Enter the amount" in text and "Choose how it was paid" in text
    assert (
        "Enter an amount more than 0"
        in owner.post(address, form(shop, amount="0")).content.decode()
    )
    assert "For which order?" not in text  # there are none


def test_pay_from_an_order(owner, shop, mehta, cement):
    order = make_order(shop, mehta, [line(cement, "10", "100")])
    order = orders.mark_sent(order=order, by=None, can_approve=True)
    text = page(owner, url("order_detail", order))
    assert "Nothing to pay yet" in text
    address = f"{NEW}?order={order.public_id}"
    assert f"{NEW}?order={order.public_id}" in text
    assert f'value="{order.public_id}" selected' in page(owner, address)
    owner.post(address, form(shop, amount="100", order=str(order.public_id)))
    assert "Paid in advance" in page(owner, url("order_detail", order))
    with scope(business=shop):
        assert SupplierPayment.objects.get().order == order
    # Another business's order or supplier isn't found.
    other = make_business(name="Other")
    theirs = make_order(other)
    assert owner.get(f"{NEW}?order={theirs.public_id}").status_code == 404
    assert owner.get(f"{NEW}?supplier={theirs.supplier.public_id}").status_code == 404


def test_undo_from_the_page(owner, mehta):
    payment = pay(mehta, "400")
    address = url("payment_undo", payment)
    assert address in page(owner, url("payment_detail", payment))
    assert (
        "Say why the payment is undone"
        in owner.post(address, {"reason": ""}, follow=True).content.decode()
        or owner.post(address, {"reason": " "}).status_code == 200
    )
    text = owner.post(address, {"reason": "Typed twice"}, follow=True).content.decode()
    assert "The payment is undone. It no longer counts." in text
    assert "Typed twice" in text and "Undo payment" not in text
    assert owner.get(address).url == url("payment_detail", payment)
    assert due(mehta) == D("1000.00")


def test_the_lists_and_the_account_page(owner, shop, mehta, cement):
    rana = gst_supplier(shop, name="Rana Cement")
    pay(rana, "250", reference="CHQ 000112", mode="cheque")
    bill(shop, mehta, cement, None)
    text = page(owner, DUES)
    assert "₹250.00 in advance" in text
    assert "1 receipt has no bill amount yet" in text
    assert "Rana Cement" in page(owner, LIST, q="000112")
    assert "Nothing matches." in page(owner, LIST, q="nobody")
    assert "Rana Cement" not in page(owner, LIST, supplier=mehta.public_id)
    text = page(owner, url("supplier_account", mehta))
    assert "Amount owed at the start" in text and "No amount" in text and "GRN/" in text
    assert "₹250.00 in advance" in page(owner, url("supplier_account", rana))


def test_who_sees_money(shop, mehta):
    payment = pay(mehta, "400")
    accountant, staff = Client(), Client()
    accountant.force_login(make_member(shop, SystemRole.ACCOUNTANT).user)
    staff.force_login(make_member(shop, SystemRole.STAFF).user)
    assert "Undo payment" in page(accountant, url("payment_detail", payment))
    assert "Mehta Steel" in page(accountant, DUES)
    for address in (
        DUES,
        LIST,
        NEW,
        url("payment_detail", payment),
        url("supplier_account", mehta),
    ):
        assert staff.get(address).status_code == 403
