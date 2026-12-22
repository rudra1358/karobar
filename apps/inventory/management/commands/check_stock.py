"""Check that every stock balance matches its ledger (brief Section 7).

    docker compose exec web python manage.py check_stock
    docker compose exec web python manage.py check_stock --business <public id>
    docker compose exec web python manage.py check_stock --fix

StockLevel is a running total kept by the stock service. This command adds up the
movements for each item and location again and compares. It should always find
nothing; a mismatch means a bug (or someone changed the database by hand).

--fix sets each wrong balance to the sum of its movements (the ledger is the truth),
in one transaction with the rows locked, and writes an Activity log entry for each.
Like every management command, it sets the business explicitly: there is no request
here, so no tenant middleware (brief 6.3).
"""

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Sum
from django_scopes import scope, scopes_disabled

from apps.businesses import audit
from apps.businesses.models import Business
from apps.inventory.models import StockLevel, StockMovement


def find_mismatches(business) -> list[tuple[StockLevel | None, int, int, object, object]]:
    """[(level or None, item_id, location_id, balance, ledger sum)] that disagree."""
    with scope(business=business):
        sums = {
            (row["item_id"], row["location_id"]): row["total"]
            for row in StockMovement.objects.for_business(business)
            .values("item_id", "location_id")
            .annotate(total=Sum("quantity"))
        }
        levels = {
            (level.item_id, level.location_id): level
            for level in StockLevel.objects.for_business(business)
        }
    problems = []
    for key in sorted(set(sums) | set(levels)):
        level = levels.get(key)
        balance = level.quantity if level else 0
        ledger = sums.get(key, 0)
        if balance != ledger:
            problems.append((level, key[0], key[1], balance, ledger))
    return problems


class Command(BaseCommand):
    help = "Check that stock balances match the movement ledger; --fix repairs them."

    def add_arguments(self, parser):
        parser.add_argument("--business", help="Only this business (its public ID).")
        parser.add_argument("--fix", action="store_true", help="Repair wrong balances.")

    def handle(self, *args, business=None, fix=False, **options):
        with scopes_disabled():  # listing businesses is the one cross-business step
            businesses = Business.objects.order_by("pk")
            if business:
                businesses = businesses.filter(public_id=business)
                if not businesses.exists():
                    raise CommandError(f"No business with public ID {business}.")
            businesses = list(businesses)
        found = 0
        for each in businesses:
            problems = find_mismatches(each)
            found += len(problems)
            for _level, item_id, location_id, balance, ledger in problems:
                self.stdout.write(
                    f"{each.name} ({each.public_id}): item {item_id} at location "
                    f"{location_id}: balance {balance}, ledger {ledger}"
                )
            if fix and problems:
                self._repair(each)
        if not found:
            self.stdout.write(self.style.SUCCESS("All stock balances match the ledger."))
        elif fix:
            self.stdout.write(self.style.WARNING(f"Repaired {found} balance(s)."))
        else:
            self.stdout.write(self.style.ERROR(f"{found} balance(s) differ. Run with --fix."))

    @transaction.atomic
    def _repair(self, business):
        with scope(business=business):
            # Lock every level of this business, then compare again under the lock, so
            # a stock entry saved meanwhile can't be overwritten.
            list(StockLevel.objects.for_business(business).select_for_update().order_by("pk"))
            for level, item_id, location_id, balance, ledger in find_mismatches(business):
                if level is None:
                    level = StockLevel.objects.create(
                        business=business, item_id=item_id, location_id=location_id
                    )
                level.quantity = ledger
                level.save(update_fields=["quantity", "updated_at"])
                audit.record(
                    business,
                    None,
                    "stock.repaired",
                    target=level.item,
                    label=level.item.name,
                    changes={"quantity": [str(balance), str(ledger)]},
                )
