import re
from pathlib import Path

import pytest
from django.conf import settings
from django.template import Context, Template
from django.test import RequestFactory
from django.urls import resolve, reverse

from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_member
from apps.core import navigation

pytestmark = pytest.mark.django_db


@pytest.fixture
def request_for(business):
    """A request for `path` by the business's Owner."""
    membership = make_member(business, SystemRole.OWNER)

    def _request(path: str, *, member=True):
        request = RequestFactory().get(path)
        request.resolver_match = resolve(path)
        request.membership = membership if member else None
        return request

    return _request


def test_no_menus_without_a_business(request_for):
    assert navigation.build(navigation.PRIMARY, request_for("/", member=False)) == []


def test_nav_only_lists_pages_that_exist(request_for):
    links = navigation.build(navigation.PRIMARY, request_for("/"))
    # Tasks and Reports appear when their apps add URLs (Phases 5-7).
    assert [link.key for link in links] == ["home", "stock", "purchases", "team", "settings"]


def test_bottom_bar_has_home_stock_orders_and_more_in_phase_4(request_for):
    links = navigation.build(navigation.BOTTOM, request_for("/"))
    assert [link.key for link in links] == ["home", "stock", "purchases", "more"]


def test_current_page_is_marked(request_for):
    links = {link.key: link for link in navigation.build(navigation.BOTTOM, request_for("/more/"))}
    assert links["more"].current
    assert not links["home"].current


def test_bottom_bar_items_exist_in_primary_or_are_more():
    primary_keys = {item.key for item in navigation.PRIMARY}
    assert {item.key for item in navigation.BOTTOM} <= primary_keys | {"more"}


def test_home_page_renders_the_layout(owner_client):
    response = owner_client.get(reverse("core:home"))
    assert response.status_code == 200
    html = response.content.decode()
    assert '<html lang="en"' in html
    assert 'href="#main"' in html  # skip link
    assert 'class="bottom-bar"' in html
    assert 'aria-current="page"' in html
    assert settings.PRODUCT_NAME in html


def test_more_page_renders(owner_client):
    response = owner_client.get(reverse("core:more"))
    assert response.status_code == 200


@pytest.mark.parametrize("url_name", ["core:home", "accounts:login"])
def test_pages_have_no_inline_scripts_or_handlers(client, owner, url_name):
    """A strict Content Security Policy blocks inline JS, so there must be none."""
    if url_name != "accounts:login":
        client.force_login(owner)
    html = client.get(reverse(url_name)).content.decode()
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), "inline <script> found"
    assert not re.search(r"\son[a-z]+=", html), "inline event handler (onclick=...) found"


def test_icon_tag_is_decorative_by_default():
    html = Template('{% load core %}{% icon "house" %}').render(Context())
    assert 'aria-hidden="true"' in html
    assert "#i-house" in html


def test_icon_tag_with_label_is_announced():
    html = Template('{% load core %}{% icon "x" "Close" %}').render(Context())
    assert 'role="img"' in html
    assert 'aria-label="Close"' in html


def test_every_icon_used_in_templates_is_in_the_sprite():
    sprite = (settings.BASE_DIR / "static" / "icons" / "sprite.svg").read_text(encoding="utf-8")
    available = set(re.findall(r'id="i-([a-z0-9-]+)"', sprite))
    used = set()
    for path in Path(settings.BASE_DIR / "templates").rglob("*.html"):
        used |= set(re.findall(r'{%\s*icon\s+"([a-z0-9-]+)"', path.read_text(encoding="utf-8")))
    used |= {item.icon for item in (*navigation.PRIMARY, *navigation.BOTTOM)}
    missing = used - available
    assert not missing, f"Add these to ICONS in tools/vendor_assets.py and rerun it: {missing}"


def test_no_multiline_hash_comments_in_templates():
    """{# ... #} only works on one line. Across lines Django prints it as text, and any
    tag inside it runs (an example {% include %} in one once included itself forever).
    Use {% comment %} ... {% endcomment %} for longer comments."""
    offenders = []
    for path in Path(settings.BASE_DIR / "templates").rglob("*.html"):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "{#" in line and "#}" not in line.split("{#", 1)[1]:
                offenders.append(f"{path.name}:{number}")
    assert not offenders, f"Multi-line {{# #}} comments: {offenders}"
