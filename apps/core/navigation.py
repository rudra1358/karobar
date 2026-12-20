"""The app's navigation, defined once (brief Section 10, D-023).

- Desktop: a top bar with up to seven sections.
- Mobile: a bottom bar with Home, Stock, Orders, Tasks and More.

A section shows up only when its URL exists, so the menus grow as phases add pages,
and there are never links to pages that aren't built yet.
"""

from dataclasses import dataclass
from functools import cache

from django.http import HttpRequest
from django.urls import NoReverseMatch, reverse
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class NavItem:
    key: str
    label: Promise  # lazy translation: becomes the right language when rendered
    icon: str  # Lucide icon name, see tools/vendor_assets.py
    url_name: str  # e.g. "inventory:item_list"
    # The item is "current" when the page's URL belongs to one of these namespaces.
    namespaces: tuple[str, ...] = ()


# Desktop top bar, in order. URL names for later phases are listed now on purpose:
# each item appears automatically once its app defines that URL.
PRIMARY = (
    NavItem("home", _("Home"), "house", "core:home"),
    NavItem("stock", _("Stock"), "package", "inventory:item_list", ("inventory",)),
    NavItem(
        "purchases",
        _("Purchases"),
        "clipboard-list",
        "purchasing:order_list",
        ("purchasing", "suppliers"),
    ),
    NavItem("tasks", _("Tasks"), "square-check", "tasks:task_list", ("tasks",)),
    NavItem("reports", _("Reports"), "chart-column", "reports:index", ("reports",)),
    NavItem("team", _("Team"), "users", "businesses:team", ("businesses",)),
    NavItem("settings", _("Settings"), "settings", "businesses:settings"),
)

# Mobile bottom bar. "Orders" is the short mobile name for Purchases.
BOTTOM = (
    PRIMARY[0],
    PRIMARY[1],
    NavItem(
        "purchases",
        _("Orders"),
        "clipboard-list",
        "purchasing:order_list",
        ("purchasing", "suppliers"),
    ),
    PRIMARY[3],
    NavItem("more", _("More"), "menu", "core:more"),
)


@cache
def _url_for(url_name: str) -> str | None:
    """The item's URL, or None if that page doesn't exist yet. Cached: URLs don't change
    while the server runs."""
    try:
        return reverse(url_name)
    except NoReverseMatch:
        return None


@dataclass(frozen=True)
class NavLink:
    key: str
    label: str
    icon: str
    url: str
    current: bool


def _is_current(item: NavItem, request: HttpRequest) -> bool:
    match = getattr(request, "resolver_match", None)
    if match is None:
        return False
    if match.view_name == item.url_name:
        return True
    return bool(item.namespaces) and match.namespace in item.namespaces


def build(items: tuple[NavItem, ...], request: HttpRequest) -> list[NavLink]:
    links = []
    for item in items:
        url = _url_for(item.url_name)
        if url is None:
            continue
        links.append(NavLink(item.key, item.label, item.icon, url, _is_current(item, request)))
    return links


def more_links(request: HttpRequest) -> list[NavLink]:
    """Sections that don't fit in the mobile bottom bar; listed on the More page."""
    in_bottom_bar = {item.key for item in BOTTOM}
    return build(tuple(i for i in PRIMARY if i.key not in in_bottom_bar), request)
