"""Fill a development database with one made-up business to click around and demo.

    docker compose run --rm web python manage.py seed_dev_data

Development only: it refuses to run unless DEBUG is on. The three people it makes sign
in with the password in DEV_SEED_PASSWORD (.env); the password is never printed.

What you get, "Shree Ganesh Hardware (demo)" in Rajkot, not GST registered (so no GSTIN,
real or fake):
- Owner Kiran Patel (Gujarati), Manager Meena Shah (English), Staff Ramesh Solanki
  (Hindi), with the mobile numbers printed at the end;
- a shop ("Main") and a godown, four categories, fourteen items with Gujarati or Hindi
  names, and a few weeks of stock in, stock out, a count correction and a move, so the
  items list has low and out-of-stock items and the ledger has history.

Everything goes through the same services as the app (create_business, create_item, the
stock service), so it is real data: the Activity log has every step, and check_stock
finds nothing wrong. Running it again does nothing if the demo business is there.
"""

import os
from decimal import Decimal as D

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django_scopes import scope, scopes_disabled

from apps.accounts.models import User
from apps.businesses import services
from apps.businesses.models import Business
from apps.businesses.permissions import SystemRole
from apps.businesses.setup import STEPS, UNITS
from apps.inventory import catalogue, items, stock
from apps.inventory.models import Location, MovementKind, Unit

NAME = "Shree Ganesh Hardware (demo)"

PEOPLE = [
    # (full name, mobile, role, app language)
    ("Kiran Patel", "+91 98123 40001", SystemRole.OWNER, "gu"),
    ("Meena Shah", "+91 98123 40002", SystemRole.MANAGER, "en"),
    ("Ramesh Solanki", "+91 98123 40003", SystemRole.STAFF, "hi"),
]

# (name, local name, unit, category, price, reorder level, in at the shop, used/sold)
ITEMS = [
    ("Cement OPC 53 grade (50 kg)", "સિમેન્ટ 53 ગ્રેડ", "bag", "Cement", "372", 100, 140, 52),
    ("White cement (5 kg)", "સફેદ સિમેન્ટ", "bag", "Cement", "210", 20, 30, 24),
    ("PVC pipe 1 inch (6 m)", "પીવીસી પાઇપ 1 ઇંચ", "pcs", "Pipes", "405.50", 40, 60, 18),
    ("PVC pipe 1/2 inch (6 m)", "પીવીસી પાઇપ અડધો ઇંચ", "pcs", "Pipes", "236", 40, 25, 22),
    ("PVC elbow 1 inch", "", "pcs", "Pipes", "18.50", 50, 200, 60),
    ("Ball valve 1 inch", "બોલ વાલ્વ", "pcs", "Plumbing", "145", 10, 24, 6),
    ("Teflon tape 12 mm", "", "roll", "Plumbing", "9.75", 100, 0, 0),
    ("Solvent cement 100 ml", "", "pcs", "Plumbing", "65", 12, 30, 9),
    ("GI wire 18 gauge", "जीआई तार", "kg", "Electrical", "96", 10, D("42.5"), D("30.75")),
    ("Copper wire 1.5 sq mm (90 m)", "तांबे का तार", "roll", "Electrical", "1450", 5, 12, 3),
    ("Switch 6 A", "स्विच", "pcs", "Electrical", "38", 50, 150, 40),
    ("Wall putty (20 kg)", "वॉल पुट्टी", "bag", "Paint", "690", 10, 18, 6),
    ("Primer white (4 l)", "", "pcs", "Paint", "780", 6, 8, 8),
    ("Paint brush 3 inch", "પેઇન્ટ બ્રશ", "pcs", "Paint", "55", 0, 40, 11),
]


class Command(BaseCommand):
    help = "Development only: add a made-up demo business with people, items and stock."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_dev_data is for development only (DEBUG is off).")
        password = os.environ.get("DEV_SEED_PASSWORD", "")
        if len(password) < 10:
            raise CommandError(
                "Set DEV_SEED_PASSWORD in .env (10 or more characters): the demo people "
                "sign in with it."
            )
        with scopes_disabled():
            if Business.objects.filter(name=NAME).exists():
                self.stdout.write(f"{NAME} is already there. Nothing to do.")
                return
            if User.objects.filter(phone__in=[phone for _n, phone, _r, _l in PEOPLE]).exists():
                raise CommandError("A demo mobile number is already in use by another account.")
        with transaction.atomic():
            business, owner = self._business(password)
            self._stock(business, owner)
        self.stdout.write(self.style.SUCCESS(f"Added {NAME}. Sign in with:"))
        for full_name, phone, role, _language in PEOPLE:
            self.stdout.write(f"  {phone}  {full_name} ({SystemRole.LABELS[role]})")
        self.stdout.write("  Password: the one in DEV_SEED_PASSWORD.")

    def _business(self, password):
        users = [
            User.objects.create_user(phone, password, full_name=name, preferred_language=lang)
            for name, phone, _role, lang in PEOPLE
        ]
        owner = users[0]
        business = services.create_business(
            name=NAME,
            created_by=owner,
            city="Rajkot",
            state="24",
            pin_code="360001",
            default_language="gu",
            # Setup already done, so the demo opens on Home.
            setup_step="",
            setup_done=[*STEPS, UNITS],
        )
        for user, (_name, _phone, role, _lang) in zip(users, PEOPLE, strict=True):
            services.add_member(
                business=business, user=user, role=services.system_role(business, role)
            )
        return business, owner

    def _stock(self, business, owner):
        godown = catalogue.create_location(
            business=business, by=owner, name="Godown", address="Behind the shop"
        )
        plumbing = catalogue.create_category(business=business, by=owner, name="Plumbing")
        categories = {
            "Cement": catalogue.create_category(business=business, by=owner, name="Cement"),
            "Plumbing": plumbing,
            "Pipes": catalogue.create_category(
                business=business, by=owner, name="Pipes", parent=plumbing
            ),
            "Electrical": catalogue.create_category(business=business, by=owner, name="Electrical"),
            "Paint": catalogue.create_category(business=business, by=owner, name="Paint"),
        }
        with scope(business=business):
            units = {u.system_key: u for u in Unit.objects.for_business(business)}
            shop = Location.objects.for_business(business).get(is_default=True)
        for name, local, unit, category, price, reorder, received, used in ITEMS:
            item = items.create_item(
                business=business,
                by=owner,
                name=name,
                local_name=local,
                unit=units[unit],
                category=categories[category],
                purchase_price=D(price),
                reorder_level=D(reorder),
                reorder_quantity=D(reorder) * 2,
            )
            if not received:
                continue  # out of stock: never bought yet
            # Half was on the shelf on day one, the rest came in later at a new price.
            whole = not units[unit].allows_decimal
            first = D(int(received) // 2) if whole else D(received) / 2
            stock.opening_stock(
                business=business,
                by=owner,
                item=item,
                location=shop,
                quantity=first,
                unit_cost=D(price),
            )
            stock.stock_in(
                business=business,
                by=owner,
                item=item,
                location=shop,
                quantity=D(received) - first,
                unit_cost=(D(price) * D("1.04")).quantize(D("0.01")),
                note="Bill 1187",
            )
            if used:
                stock.stock_out(
                    business=business,
                    by=owner,
                    item=item,
                    location=shop,
                    quantity=D(used),
                    reason=MovementKind.STOCK_OUT_SOLD,
                )
            if name.startswith("Cement OPC"):
                stock.transfer(
                    business=business,
                    by=owner,
                    item=item,
                    from_location=shop,
                    to_location=godown,
                    quantity=D(40),
                    note="Godown stock",
                )
                stock.correct_count(
                    business=business,
                    by=owner,
                    item=item,
                    location=godown,
                    counted=D(39),
                    expected=D(40),
                    note="One bag torn",
                )
