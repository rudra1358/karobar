"""Phase 3 pages in a real browser: three languages, phone and desktop.

The same checks as the Phase 2 pages (test_business_pages.check): fits the screen,
44 px tap targets, axe, no console or CSP errors. The business has realistic stock:
a second location, categories, Gujarati names, low and out-of-stock items.
"""

from decimal import Decimal as D

import pytest
from django.conf import settings
from django.test import Client
from django_scopes import scope

from .conftest import LANGUAGES, VIEWPORTS
from .test_business_pages import check

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.fixture
def shop(live_server):
    """An Owner's session cookie and the public IDs the pages need. Names are fictional."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.businesses.permissions import SystemRole
    from apps.businesses.tests.factories import make_business, make_member
    from apps.inventory import catalogue, importing, stock
    from apps.inventory.tests.factories import main_location, make_item

    membership = make_member(make_business(name="Shree Ganesh Traders"), SystemRole.OWNER)
    business, owner = membership.business, membership.user
    godown = catalogue.create_location(business=business, by=owner, name="Main godown")
    plumbing = catalogue.create_category(business=business, by=owner, name="Plumbing")
    pipes = catalogue.create_category(business=business, by=owner, name="Pipes", parent=plumbing)
    cement = catalogue.create_category(business=business, by=owner, name="Cement")
    rows = [
        ("Cement OPC 53 grade (50 kg)", "સિમેન્ટ 53 ગ્રેડ", "bag", cement, 86, 100, 372),
        ("PVC pipe 1 inch (6 m)", "પીવીસી પાઇપ 1 ઇંચ", "pcs", pipes, 14, 40, D("405.50")),
        ("Teflon tape 12 mm", "", "roll", plumbing, 0, 100, D("9.75")),
        ("GI wire 18 gauge", "जीआई तार", "kg", None, D("42.5"), 10, 96),
    ]
    found = {}
    for name, local, unit_key, category, quantity, reorder, cost in rows:
        item = make_item(
            business,
            name,
            unit_key=unit_key,
            local_name=local,
            category=category,
            reorder_level=D(reorder),
            purchase_price=D(cost),
        )
        if quantity:
            stock.stock_in(
                business=business,
                by=owner,
                item=item,
                location=main_location(business),
                quantity=D(quantity),
                unit_cost=D(cost),
            )
        found[name] = item
    pipe = found["PVC pipe 1 inch (6 m)"]
    stock.transfer(
        business=business,
        by=owner,
        item=pipe,
        from_location=main_location(business),
        to_location=godown,
        quantity=D(4),
    )
    with scope(business=business):
        first_entry = pipe.movements.order_by("id").first()
    upload = SimpleUploadedFile(
        "items.csv",
        (
            "Item name,Name in Gujarati or Hindi,Unit,Category,In stock now,Colour\n"
            "Ball valve 1 inch,બોલ વાલ્વ 1 ઇંચ,pcs,Plumbing,12,Red\n"
            "Wall putty (20 kg),वॉल पुट्टी,bag,Paint,5,\n"
            "Cement OPC 53 grade (50 kg),,bag,,,\n"
            "Elbow 1 inch,,pcs,Pipes,2.5,\n"
            "Hacksaw blade,,pieces please,,,\n"
        ).encode(),
    )
    job = importing.create_job(business=business, by=owner, kind="items", upload=upload)
    client = Client()
    client.force_login(owner)
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    return {
        "cookies": [
            {"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}
        ],
        "item": pipe.public_id,
        "entry": first_entry.public_id,
        "category": pipes.public_id,
        "location": godown.public_id,
        "job": job.public_id,
    }


PAGES = {
    "items": "/stock/",
    "items-low": "/stock/?stock=low",
    "items-search-none": "/stock/?q=tile",
    "item-new": "/stock/items/new/",
    "item": "/stock/items/{item}/",
    "item-edit": "/stock/items/{item}/edit/",
    "item-history": "/stock/items/{item}/history/",
    "pick-item": "/stock/in/?q=pipe",
    "stock-in": "/stock/in/?item={item}",
    "stock-out": "/stock/out/?item={item}",
    "stock-count": "/stock/count/?item={item}",
    "stock-move": "/stock/move/?item={item}",
    "undo": "/stock/entries/{entry}/undo/",
    "home-with-stock": "/",
    "units": "/stock/units/",
    "categories": "/stock/categories/",
    "category": "/stock/categories/{category}/",
    "setup-units": "/setup/?step=language",
    "setup-items": "/setup/?step=items",
    "import": "/stock/import/",
    "import-preview": "/stock/import/{job}/",
    "locations": "/settings/locations/",
    "location": "/settings/locations/{location}/",
}


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("name", PAGES)
def test_stock_pages(open_page, shop, name, lang, viewport):
    path = PAGES[name].format(**shop)
    opened = open_page(path, lang=lang, viewport=viewport, cookies=shop["cookies"])
    check(opened, name, lang, viewport)


def test_an_empty_items_list_says_what_to_do(open_page, owner_cookies):
    opened = open_page("/stock/", cookies=owner_cookies)
    check(opened, "items-empty", "en", "phone")
    assert opened.page.get_by_role("heading", name="No items yet").is_visible()
