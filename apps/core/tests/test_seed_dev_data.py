"""The development seed command (Phase 3 step 10)."""

from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django_scopes import scope, scopes_disabled

from apps.accounts.models import User
from apps.businesses.models import Business
from apps.businesses.setup import checklist
from apps.inventory import item_list
from apps.inventory.management.commands.check_stock import find_mismatches
from apps.inventory.models import Item, StockMovement
from apps.purchasing import payments
from apps.purchasing.models import PurchaseOrder
from apps.suppliers.models import Supplier

pytestmark = pytest.mark.django_db

PASSWORD = "seed-pass-for-tests-only"


def _seed(settings, monkeypatch) -> str:
    settings.DEBUG = True
    monkeypatch.setenv("DEV_SEED_PASSWORD", PASSWORD)
    out = StringIO()
    call_command("seed_dev_data", stdout=out)
    return out.getvalue()


def test_seeds_a_demo_business_with_consistent_stock(settings, monkeypatch):
    out = _seed(settings, monkeypatch)
    assert "+91 98123 40001" in out
    assert PASSWORD not in out
    with scopes_disabled():
        business = Business.objects.get(name__endswith="(demo)")
    assert not business.gst_registered
    assert business.gstin == ""
    assert checklist(business) == []
    with scope(business=business):
        assert Item.objects.for_business(business).count() == 14
        assert StockMovement.objects.for_business(business).count() > 30
        assert item_list.low_stock_count(business) >= 3
        statuses = PurchaseOrder.objects.for_business(business).values_list("status", flat=True)
        assert sorted(statuses) == [
            "draft",
            "partly_received",
            "pending_approval",
            "received",
            "sent",
        ]
        assert not Supplier.objects.for_business(business).exclude(gstin="").exists()
    # 18,500 at the start + 40 bags at 378 - 8,000 paid, and 20 pipes at 402.
    assert payments.totals(business)["owed"] == 18500 + 15120 - 8000 + 8040
    assert find_mismatches(business) == []
    owner = User.objects.get(phone="+919812340001")
    assert owner.check_password(PASSWORD)


def test_running_it_again_adds_nothing(settings, monkeypatch):
    _seed(settings, monkeypatch)
    assert "already there" in _seed(settings, monkeypatch)
    with scopes_disabled():
        assert Business.objects.filter(name__endswith="(demo)").count() == 1


def test_refuses_without_debug_or_a_password(settings, monkeypatch):
    settings.DEBUG = False
    monkeypatch.setenv("DEV_SEED_PASSWORD", PASSWORD)
    with pytest.raises(CommandError, match="development only"):
        call_command("seed_dev_data")
    settings.DEBUG = True
    monkeypatch.setenv("DEV_SEED_PASSWORD", "short")
    with pytest.raises(CommandError, match="DEV_SEED_PASSWORD"):
        call_command("seed_dev_data")
