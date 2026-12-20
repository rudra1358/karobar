"""The operator area: create a business with an owner invite, pause it, set its limit."""

import re

import pytest
from django.test import Client
from django.urls import reverse
from django_scopes import scope, scopes_disabled

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory, sign_in_verified
from apps.businesses.models import AuditEvent, Business, Membership
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_member

pytestmark = pytest.mark.django_db


@pytest.fixture
def operator():
    return UserFactory(is_staff=True, full_name="Rudra (operator)")


@pytest.fixture
def operator_client(operator):
    return sign_in_verified(Client(), operator)


def test_create_a_business_and_its_owner_joins(operator_client):
    response = operator_client.post(
        reverse("operator:business_create"),
        {
            "name": "Patel Hardware",
            "city": "Surat",
            "state": "24",
            "default_language": "gu",
            "owner_name": "Kiran Patel",
            "owner_phone": "98123 00070",
        },
    )
    html = response.content.decode()
    assert response.status_code == 200
    link = re.search(r'value="(http://testserver/invite/[^"]+/)"', html).group(1)
    assert "https://wa.me/919812300070?text=" in html

    with scopes_disabled():
        business = Business.objects.get(name="Patel Hardware")
    assert business.state == "24"
    assert business.default_language == "gu"

    owner = Client()
    path = link.removeprefix("http://testserver")
    owner.post(path, {"full_name": "Kiran Patel", "password": "hardware-shop-7", "language": "gu"})
    user = User.objects.get(phone="+919812300070")
    with scopes_disabled():
        assert Membership.objects.get(user=user).role.system_key == SystemRole.OWNER
    # A new owner's Home starts with first-login setup.
    assert owner.get(reverse("core:home")).url == reverse("businesses:setup")


def test_list_shows_businesses_with_member_counts(operator_client, business):
    make_member(business, SystemRole.STAFF)
    html = operator_client.get(reverse("operator:business_list")).content.decode()
    assert business.name in html
    assert "1 person" in html


def test_pause_and_turn_back_on(operator_client, business, owner_client):
    url = reverse("operator:business_status", args=[business.public_id])
    operator_client.post(url, {"status": "suspended"})
    business.refresh_from_db()
    assert not business.is_active
    assert owner_client.get(reverse("core:home")).status_code == 403

    operator_client.post(url, {"status": "active"})
    assert owner_client.get(reverse("core:home")).status_code == 200
    with scope(business=business):
        actions = set(AuditEvent.objects.for_business(business).values_list("action", flat=True))
    assert {"business.suspended", "business.reactivated"} <= actions


def test_operator_actions_show_as_support_in_the_owners_log(
    operator_client, business, owner_client
):
    operator_client.post(
        reverse("operator:business_status", args=[business.public_id]), {"status": "suspended"}
    )
    operator_client.post(
        reverse("operator:business_status", args=[business.public_id]), {"status": "active"}
    )
    html = owner_client.get(reverse("businesses:activity")).content.decode()
    assert "Karobar support" in html
    assert "Rudra (operator)" not in html


def test_member_limit_cannot_go_below_active_people(operator_client, business, owner):
    make_member(business, SystemRole.STAFF)
    url = reverse("operator:business_limit", args=[business.public_id])
    response = operator_client.post(url, {"max_members": 1})
    assert response.status_code == 400
    assert "already has 2 active people" in response.content.decode()
    assert operator_client.post(url, {"max_members": 25}).status_code == 302
    business.refresh_from_db()
    assert business.max_members == 25


def test_detail_shows_counts_not_business_records(operator_client, business, owner):
    html = operator_client.get(
        reverse("operator:business_detail", args=[business.public_id])
    ).content.decode()
    assert "Active people" in html
    assert "1 / 10" in html


def test_admin_url_comes_from_settings(settings):
    assert reverse("admin:index") == f"/{settings.ADMIN_URL}"
