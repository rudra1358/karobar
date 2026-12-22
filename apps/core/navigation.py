"""The app's navigation, defined once (brief Section 10, D-023).

- Desktop: a top bar with up to seven sections.
- Mobile: a bottom bar with Home, Stock, Orders, Tasks and More.

A section shows up only when its URL exists, so the menus grow as phases add pages,
and there are never links to pages that aren't built yet. It also needs the role to
have the section's permission: Staff never see Reports, Team or Settings.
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
    # Shown only to members whose role has this permission (None: every member).
    permission: str | None = None
    # Other pages that belong to this section, by URL name prefix ("businesses:role").
    also: tuple[str, ...] = ()
    # Pages in one of `namespaces` that belong to another section instead.
    exclude: tuple[str, ...] = ()


# Desktop top bar, in order. URL names for later phases are listed now on purpose:
# each item appears automatically once its app defines that URL.
PRIMARY = (
    NavItem("home", _("Home"), "house", "core:home"),
    NavItem(
        "stock",
        _("Stock"),
        "package",
        "inventory:item_list",
        ("inventory",),
        "items.view",
        exclude=("inventory:location", "inventory:stock_rules"),
    ),
    NavItem(
        "purchases",
        _("Purchases"),
        "clipboard-list",
        "purchasing:order_list",
        ("purchasing", "suppliers"),
        "purchasing.po.view",
    ),
    NavItem("tasks", _("Tasks"), "square-check", "tasks:task_list", ("tasks",)),
    NavItem("reports", _("Reports"), "chart-column", "reports:index", ("reports",), "reports.view"),
    NavItem("team", _("Team"), "users", "businesses:team", (), "team.manage", ("businesses:role",)),
    NavItem(
        "settings",
        _("Settings"),
        "settings",
        "businesses:settings",
        (),
        "settings.manage",
        ("inventory:location", "inventory:stock_rules"),
    ),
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
        "purchasing.po.view",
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
    # "businesses:team" is also current on "businesses:team_member" and the like.
    if match.view_name == item.url_name or match.view_name.startswith(f"{item.url_name}_"):
        return True
    if any(match.view_name.startswith(prefix) for prefix in item.exclude):
        return False
    if any(match.view_name.startswith(prefix) for prefix in item.also):
        return True
    return bool(item.namespaces) and match.namespace in item.namespaces


def _allowed(item: NavItem, request: HttpRequest) -> bool:
    membership = getattr(request, "membership", None)
    if membership is None:
        return False  # no menus without an active business
    return item.permission is None or membership.has_perm(item.permission)


def build(items: tuple[NavItem, ...], request: HttpRequest) -> list[NavLink]:
    links = []
    for item in items:
        url = _url_for(item.url_name)
        if url is None or not _allowed(item, request):
            continue
        links.append(NavLink(item.key, item.label, item.icon, url, _is_current(item, request)))
    return links


def more_links(request: HttpRequest) -> list[NavLink]:
    """Sections that don't fit in the mobile bottom bar; listed on the More page."""
    in_bottom_bar = {item.key for item in BOTTOM}
    return build(tuple(i for i in PRIMARY if i.key not in in_bottom_bar), request)
