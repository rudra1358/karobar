"""Every permission a role can have, in plain language (brief Section 6.4).

A permission is a short code like "purchasing.po.approve". Views check codes
(`@permission_required("team.manage")`), templates check them (`{% can %}`), and the
Roles page shows the labels as checkboxes.

The catalogue already lists modules that are built in later phases, so the default
roles mean something from the first day and nobody has to edit roles after each phase.

Owner-only permissions (team, roles, business settings, activity log) can't be given
to any other role: the brief says only Owners manage those.
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class Permission:
    code: str
    label: str  # what the Roles page shows: "Can ..." is implied by the heading
    module: str


@dataclass(frozen=True)
class Module:
    key: str
    label: str


MODULES: tuple[Module, ...] = (
    Module("items", _("Items and stock")),
    Module("suppliers", _("Suppliers")),
    Module("purchasing", _("Purchase orders")),
    Module("payments", _("Payments")),
    Module("tasks", _("Tasks")),
    Module("reports", _("Reports")),
    Module("owner", _("Owner only")),
)

CATALOGUE: tuple[Permission, ...] = (
    Permission("items.view", _("See items"), "items"),
    Permission("items.manage", _("Add and edit items"), "items"),
    Permission("stock.view", _("See stock levels"), "items"),
    Permission("stock.adjust", _("Record stock coming in and going out"), "items"),
    Permission("stock.count", _("Correct stock after counting"), "items"),
    Permission("prices.purchase.view", _("See purchase prices and costs"), "items"),
    Permission("suppliers.view", _("See suppliers"), "suppliers"),
    Permission("suppliers.manage", _("Add and edit suppliers"), "suppliers"),
    Permission("purchasing.po.view", _("See purchase orders"), "purchasing"),
    Permission("purchasing.po.manage", _("Create and edit purchase orders"), "purchasing"),
    Permission("purchasing.po.approve", _("Approve purchase orders"), "purchasing"),
    Permission("purchasing.receive", _("Receive goods"), "purchasing"),
    Permission("payments.view", _("See supplier payments and dues"), "payments"),
    Permission("payments.manage", _("Record supplier payments"), "payments"),
    Permission("tasks.view_all", _("See everyone's tasks"), "tasks"),
    Permission("tasks.manage", _("Create and assign tasks"), "tasks"),
    Permission("reports.view", _("See reports"), "reports"),
    Permission("team.manage", _("Invite people, change roles and deactivate people"), "owner"),
    Permission("settings.manage", _("Change business settings"), "owner"),
    Permission("audit.view", _("See the activity log"), "owner"),
)

BY_CODE: dict[str, Permission] = {p.code: p for p in CATALOGUE}
ALL_CODES: frozenset[str] = frozenset(BY_CODE)
OWNER_ONLY: frozenset[str] = frozenset(p.code for p in CATALOGUE if p.module == "owner")
ASSIGNABLE: frozenset[str] = ALL_CODES - OWNER_ONLY


class SystemRole:
    """The four roles every business starts with. Their labels are translated."""

    OWNER = "owner"
    MANAGER = "manager"
    STAFF = "staff"
    ACCOUNTANT = "accountant"

    LABELS = {
        OWNER: _("Owner"),
        MANAGER: _("Manager"),
        STAFF: _("Staff"),
        ACCOUNTANT: _("Accountant"),
    }
    DESCRIPTIONS = {
        OWNER: _("Everything, including the team, roles and business settings."),
        MANAGER: _("Everything except the team, roles and business settings."),
        STAFF: _("Their own tasks, stock in and out, and receiving goods. No prices."),
        ACCOUNTANT: _("Mostly reading: prices, orders, payments and reports."),
    }
    CHOICES = [(key, label) for key, label in LABELS.items()]


DEFAULT_PERMISSIONS: dict[str, frozenset[str]] = {
    SystemRole.OWNER: ALL_CODES,
    SystemRole.MANAGER: ASSIGNABLE,
    SystemRole.STAFF: frozenset({"items.view", "stock.view", "stock.adjust", "purchasing.receive"}),
    SystemRole.ACCOUNTANT: frozenset(
        {
            "items.view",
            "stock.view",
            "prices.purchase.view",
            "suppliers.view",
            "purchasing.po.view",
            "payments.view",
            "payments.manage",
            "reports.view",
        }
    ),
}


def unknown_codes(codes) -> set[str]:
    return set(codes) - ALL_CODES
