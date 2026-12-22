"""Sharing an order (Phase 4 step 6): the link to the PDF, who can open it, when it stops
working, and the WhatsApp message. The phone's share menu is in tests/e2e."""

from datetime import timedelta
from decimal import Decimal as D
from urllib.parse import parse_qs, urlsplit

import pytest
from django.db import IntegrityError, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django_scopes import scope

from apps.businesses import audit
from apps.businesses.models import AuditEvent, Business
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.inventory.tests.factories import make_item
from apps.purchasing import orders, sharing
from apps.purchasing.models import OrderStatus, PurchaseOrder, ShareLink
from apps.purchasing.tests.factories import (
    gst_business,
    gst_supplier,
    line,
    make_order,
    rate,
    seed_gst_rates,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def shop():
    return gst_business()


@pytest.fixture
def owner(shop):
    return make_member(shop, SystemRole.OWNER).user


@pytest.fixture
def supplier(shop):
    return gst_supplier(shop, name="Mehta Steel", phone="+919812340011")


@pytest.fixture
def cement(shop):
    return make_item(shop, "Cement OPC 53", unit_key="bag", gst_rate=rate(18))


@pytest.fixture
def order(shop, owner, supplier, cement):
    draft = make_order(shop, supplier, [line(cement, "10", "372")], by=owner)
    return orders.mark_sent(order=draft, by=owner, can_approve=True)


@pytest.fixture
def owner_client(owner):
    client = Client()
    client.force_login(owner)
    return client


def _url(link) -> str:
    return reverse("purchasing:shared_pdf", args=[sharing.token_for(link)])


def _open(link, client=None):
    return (client or Client()).get(_url(link))


def _links(order):
    with scope(business=order.business):
        return list(ShareLink.objects.for_business(order.business).filter(order=order))


def _set(order, **fields):
    with scope(business=order.business):
        PurchaseOrder.objects.for_business(order.business).filter(pk=order.pk).update(**fields)
    order.refresh_from_db()


# --- Opening the link ------------------------------------------------------------------------


def test_the_supplier_opens_the_pdf_without_signing_in(order, owner):
    link = sharing.make_link(order=order, by=owner)
    response = _open(link)
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert response["Content-Disposition"] == 'inline; filename="PO-2026-27-0001.pdf"'
    assert "no-store" in response["Cache-Control"]
    assert response["X-Robots-Tag"] == "noindex, nofollow"
    assert response["Referrer-Policy"] == "no-referrer"
    assert Client().post(_url(link)).status_code == 405


def test_someone_signed_in_to_another_business_can_open_it_too(order, owner):
    """The link is the proof, whoever opens it: the page mustn't trip on the visitor's own
    business (its scope is on during the request)."""
    link = sharing.make_link(order=order, by=owner)
    other = make_member(make_business(name="Kanu Kirana"), SystemRole.OWNER).user
    client = Client()
    client.force_login(other)
    assert _open(link, client).status_code == 200


def test_a_changed_or_made_up_token_opens_nothing(order, owner):
    link = sharing.make_link(order=order, by=owner)
    token = sharing.token_for(link)
    public_id, signature = token.split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]
    for bad in (
        public_id,
        f"{public_id}.",
        f"{public_id}.{flipped}",
        f"{order.public_id.hex}.{signature}",  # another object's ID
        sharing._signer.sign("not-an-id"),
        sharing._signer.sign("0" * 32),  # signed, but no such link
        "x" * 5000,
    ):
        response = Client().get(reverse("purchasing:shared_pdf", args=[bad]))
        assert response.status_code == 404, bad


def test_a_dead_link_says_so_and_names_nobody(order, owner):
    link = sharing.make_link(order=order, by=owner)
    sharing.turn_off(order=order, by=owner)
    response = _open(link)
    page = response.content.decode()
    assert response.status_code == 404
    assert "Ask the business that sent it for a new link." in page
    for private in ("Shree Ganesh", "Mehta", order.number):
        assert private not in page
    assert response["X-Robots-Tag"] == "noindex, nofollow"


def test_a_link_works_for_30_days(order, owner):
    link = sharing.make_link(order=order, by=owner)
    assert timedelta(days=29, hours=23) < link.expires_at - timezone.now() <= timedelta(days=30)
    with scope(business=order.business):
        ShareLink.objects.filter(pk=link.pk).update(expires_at=timezone.now())
    assert _open(link).status_code == 404


def test_a_paused_business_shares_nothing_until_it_is_back(order, owner):
    link = sharing.make_link(order=order, by=owner)
    Business.objects.filter(pk=order.business_id).update(status=Business.Status.SUSPENDED)
    assert _open(link).status_code == 404
    Business.objects.filter(pk=order.business_id).update(status=Business.Status.ACTIVE)
    assert _open(link).status_code == 200


def test_opening_links_is_rate_limited(order, monkeypatch):
    monkeypatch.setattr("apps.core.ratelimit.hit", lambda *args, **kwargs: False)
    response = Client().get(reverse("purchasing:shared_pdf", args=["x"]))
    assert response.status_code == 429


# --- Making and turning off ------------------------------------------------------------------


def test_a_second_tap_gives_the_same_link(order, owner):
    first = sharing.make_link(order=order, by=owner)
    assert sharing.make_link(order=order, by=owner) == first
    assert len(_links(order)) == 1


@pytest.mark.django_db(transaction=True)
def test_two_taps_at_once_make_one_link():
    from tests.concurrency import run_at_once

    seed_gst_rates()
    shop = gst_business()
    order = orders.mark_sent(order=make_order(shop), by=None, can_approve=True)
    outcomes = run_at_once(
        lambda: sharing.make_link(order=order, by=None),
        lambda: sharing.make_link(order=order, by=None),
    )
    assert outcomes[0] == outcomes[1] == _links(order)[0]
    assert len(_links(order)) == 1


def test_an_expired_link_makes_way_for_a_new_one(order, owner):
    old = sharing.make_link(order=order, by=owner)
    with scope(business=order.business):
        ShareLink.objects.filter(pk=old.pk).update(expires_at=timezone.now())
    new = sharing.make_link(order=order, by=owner)
    assert new != old
    assert _open(new).status_code == 200
    assert _open(old).status_code == 404


def test_the_database_allows_one_working_link_per_order(order, owner):
    sharing.make_link(order=order, by=owner)
    with scope(business=order.business), pytest.raises(IntegrityError), transaction.atomic():
        ShareLink.objects.create(
            business=order.business, order=order, expires_at=timezone.now() + timedelta(days=1)
        )


def test_changing_the_order_turns_the_old_link_off(order, owner, cement):
    link = sharing.make_link(order=order, by=owner)
    with scope(business=order.business):
        saved = order.lines.get()
    orders.change_order(
        order=order,
        by=owner,
        lines=[orders.LineInput(item=cement, quantity=D("12"), rate=D("372"), line=saved)],
        can_approve=True,
        reason="More bags",
    )
    assert _open(link).status_code == 404
    order.refresh_from_db()
    assert _open(sharing.make_link(order=order, by=owner)).status_code == 200


def test_cancelling_turns_the_link_off(order, owner):
    link = sharing.make_link(order=order, by=owner)
    orders.cancel(order=order, by=owner, reason="Too late")
    assert _open(link).status_code == 404


def test_closing_short_turns_the_link_off(order, owner):
    link = sharing.make_link(order=order, by=owner)
    _set(order, status=OrderStatus.PARTLY_RECEIVED)
    assert _open(link).status_code == 200
    orders.close_short(order=order, by=owner, reason="No more stock")
    assert _open(link).status_code == 404


def test_the_activity_log_says_who_shared(order, owner):
    sharing.make_link(order=order, by=owner)
    sharing.make_link(order=order, by=owner)  # the same link: nothing new to log
    assert sharing.turn_off(order=order, by=owner)
    assert not sharing.turn_off(order=order, by=owner)
    with scope(business=order.business):
        events = AuditEvent.objects.for_business(order.business).filter(
            action__startswith="order.link_"
        )
        texts = [str(audit.describe(event)) for event in events.order_by("id")]
    assert len(texts) == 2
    assert "Made a link to the PDF" in texts[0]
    assert "Turned off the link" in texts[1]


# --- The order's page ------------------------------------------------------------------------


def _detail(order) -> str:
    return reverse("purchasing:order_detail", args=[order.public_id])


def test_the_page_makes_a_link_and_a_whatsapp_message(order, owner_client):
    page = owner_client.get(_detail(order)).content.decode()
    assert "Make a link for WhatsApp" in page
    response = owner_client.post(reverse("purchasing:order_share", args=[order.public_id]))
    assert response.url == f"{_detail(order)}#share-h"

    share = owner_client.get(_detail(order)).context["share"]
    link = _links(order)[0]
    assert share["url"] == f"http://testserver{_url(link)}"
    parts = urlsplit(share["whatsapp"])
    assert (parts.netloc, parts.path) == ("wa.me", "/919812340011")
    text = parse_qs(parts.query)["text"][0]
    assert text.splitlines()[:2] == [
        "Hello Mehta Steel, this is purchase order PO/2026-27/0001 from Shree Ganesh Traders.",
        "1 item, total ₹4,390.00",
    ]
    assert text.endswith(share["url"])

    response = owner_client.post(
        reverse("purchasing:order_share_off", args=[order.public_id]), follow=True
    )
    assert "The link is turned off." in response.content.decode()
    assert _open(link).status_code == 404


def test_the_message_is_in_the_orders_language_and_says_it_replaces(order, owner):
    _set(order, language="gu", revision=1, expected_date=timezone.localdate())
    link = sharing.make_link(order=order, by=owner)
    lines = sharing.message(link, "https://example.com/p/x/").splitlines()
    assert len(lines) == 5
    assert "ખરીદ ઓર્ડર" in lines[0]
    assert f"{timezone.localdate():%d/%m/%Y}" in lines[3]


def test_without_a_number_whatsapp_asks_who(shop, owner, cement, owner_client):
    nameless = gst_supplier(shop, name="Rana Cement")
    order = make_order(shop, nameless, [line(cement, "1", "372")], by=owner)
    order = orders.mark_sent(order=order, by=owner, can_approve=True)
    sharing.make_link(order=order, by=owner)
    response = owner_client.get(_detail(order))
    assert response.context["share"]["whatsapp"].startswith("https://wa.me/?text=")
    assert "no mobile number saved" in response.content.decode()


def test_a_draft_or_finished_order_cant_be_shared(shop, owner, supplier, cement, owner_client):
    draft = make_order(shop, supplier, [line(cement, "1", "372")], by=owner)
    assert owner_client.get(_detail(draft)).context["share"] is None
    response = owner_client.post(
        reverse("purchasing:order_share", args=[draft.public_id]), follow=True
    )
    assert "Only an order that is sent to the supplier can be shared." in response.content.decode()
    assert _links(draft) == []


def test_a_received_orders_link_can_still_be_turned_off(order, owner, owner_client):
    sharing.make_link(order=order, by=owner)
    _set(order, status=OrderStatus.RECEIVED)
    page = owner_client.get(_detail(order)).content.decode()
    assert "Turn off link" in page
    assert "Share on WhatsApp" not in page
