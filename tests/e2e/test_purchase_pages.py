"""Phase 4 pages in a real browser: three languages, phone and desktop.

The same checks as the earlier pages (test_business_pages.check): fits the screen,
44 px tap targets, axe, no console or CSP errors. Names, phone numbers and GSTINs are
made up (fake_gstin: a fictional PAN with a correct check character).
"""

from decimal import Decimal as D

import pytest
from django.conf import settings
from django.test import Client

from .conftest import LANGUAGES, VIEWPORTS
from .test_business_pages import check

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


@pytest.fixture
def buyer(live_server):
    """An Owner's session cookie and the public IDs the pages need."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.businesses.permissions import SystemRole
    from apps.businesses.tests.factories import make_business, make_member
    from apps.inventory import importing
    from apps.suppliers.tests.factories import fake_gstin, make_supplier

    membership = make_member(make_business(name="Shree Ganesh Traders"), SystemRole.OWNER)
    business, owner = membership.business, membership.user
    business.state = "24"
    business.save()
    mehta = make_supplier(
        business,
        name="Mehta Steel and Pipes",
        contact_person="Kiran Mehta",
        phone="+919812340011",
        registration="registered",
        gstin=fake_gstin("24"),
        state="27",  # differs from the GSTIN: the page warns
        city="Ahmedabad",
        payment_days=30,
        opening_balance=D("18500"),
    )
    make_supplier(business, name="શ્રી ગણેશ ટ્રેડર્સ", city="Rajkot", phone="+919812340022")
    make_supplier(business, name="श्री गणेश ट्रेडर्स", city="Indore")
    upload = SimpleUploadedFile(
        "suppliers.csv",
        (
            b"Supplier name,Phone,GSTIN,State\n"
            b"Asha Paints,98123 40033,,Gujarat\n"
            b"Mehta Steel and Pipes,,,\n"
            b"Ravi Transport,12,,Gujrat\n"
        ),
    )
    job = importing.create_job(business=business, by=owner, kind="suppliers", upload=upload)
    client = Client()
    client.force_login(owner)
    session = client.cookies[settings.SESSION_COOKIE_NAME].value
    return {
        "cookies": [
            {"name": settings.SESSION_COOKIE_NAME, "value": session, "url": live_server.url}
        ],
        "supplier": mehta.public_id,
        "job": job.public_id,
    }


PAGES = {
    "suppliers": "/suppliers/",
    "suppliers-search-none": "/suppliers/?q=tile",
    "supplier-new": "/suppliers/new/",
    "supplier": "/suppliers/{supplier}/",
    "supplier-edit": "/suppliers/{supplier}/edit/",
    "supplier-import": "/suppliers/import/",
    "supplier-import-preview": "/suppliers/import/{job}/",
    "purchase-settings": "/settings/#purchase-h",
}


@pytest.mark.parametrize("viewport", VIEWPORTS)
@pytest.mark.parametrize("lang", LANGUAGES)
@pytest.mark.parametrize("name", PAGES)
def test_purchase_pages(open_page, buyer, name, lang, viewport):
    path = PAGES[name].format(**buyer)
    opened = open_page(path, lang=lang, viewport=viewport, cookies=buyer["cookies"])
    check(opened, name, lang, viewport)


def test_an_empty_suppliers_list_says_what_to_do(open_page, owner_cookies):
    opened = open_page("/suppliers/", cookies=owner_cookies)
    check(opened, "suppliers-empty", "en", "phone")
    assert opened.page.get_by_role("heading", name="No suppliers yet").is_visible()


def test_the_gstin_box_shows_only_for_registered_suppliers(open_page, owner_cookies):
    opened = open_page("/suppliers/new/", cookies=owner_cookies)
    page = opened.page
    gstin = page.get_by_label("GSTIN", exact=True)
    assert not gstin.is_visible()
    page.get_by_label("GST registered", exact=True).check()
    assert gstin.is_visible()
    page.get_by_label("Composition scheme (charges no GST)").check()
    assert gstin.is_visible()
    page.get_by_label("Not GST registered").check()
    assert not gstin.is_visible()
