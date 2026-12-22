"""Every URL in the app, with who may use it.

tests/test_url_registry.py fails if a URL exists that isn't listed here, or if this file
lists a URL that no longer exists. tests/test_isolation.py then requests every listed
URL as the wrong people (anonymous, no business, paused business, wrong role, another
business) and checks each is refused. So a new view can't be added without someone
deciding who may open it, and the harness proves the view does what this file says.

Add new URLs by their name: "<app namespace>:<url name>".
"""

from collections.abc import Callable
from dataclasses import dataclass, field

MEMBER = "member"  # any active member of the business (same value as decorators.MEMBER)


@dataclass(frozen=True)
class Spec:
    # Which methods the view answers. The harness uses GET when it's allowed, else POST.
    methods: tuple[str, ...] = ("GET",)
    # Status for someone who IS allowed (a POST that works usually redirects: 302).
    ok_status: int = 200
    # Arguments for reverse(), for URLs that take some (not TenantObject: see `make`).
    url_kwargs: dict = field(default_factory=dict)

    @property
    def method(self) -> str:
        return "get" if "GET" in self.methods else "post"


@dataclass(frozen=True)
class Public(Spec):
    """Anyone, signed in or not: sign-in page, language switch, error pages."""


@dataclass(frozen=True)
class SignedIn(Spec):
    """Any signed-in person; no business needed (switching business, own account)."""


@dataclass(frozen=True)
class Operator(Spec):
    """Operator staff only (User.is_staff) with two-step sign-in. Everyone else: 404, as
    if it didn't exist. `make(business)` gives the URL's arguments for pages about one
    business, e.g. lambda b: {"public_id": b.public_id}."""

    make: Callable | None = None


@dataclass(frozen=True)
class Tenant(Spec):
    """A page of the active business. `perm` is a permission code, a tuple of codes (any
    one of them is enough) or MEMBER."""

    perm: str | tuple[str, ...] = ""


@dataclass(frozen=True)
class TenantObject(Tenant):
    """A page about one object of the business, addressed by its public ID.

    `make(business)` creates such an object. The harness makes one in business A and
    requests it while signed in to business B: it must be 404, and the row unchanged.
    `kwargs(obj)` gives the URL's arguments (default: {"public_id": obj.public_id}).
    """

    make: Callable | None = None
    kwargs: Callable = field(default=lambda obj: {"public_id": obj.public_id})


def _staff_member(business):
    """A Staff membership in `business` (for Team pages about one person)."""
    from apps.businesses.permissions import SystemRole
    from apps.businesses.tests.factories import make_member

    return make_member(business, SystemRole.STAFF)


def _waiting_invite(business):
    from apps.businesses import invites, services
    from apps.businesses.permissions import SystemRole

    role = services.system_role(business, SystemRole.STAFF)
    invite, _token = invites.make_invite(
        business=business, role=role, name="Test Invitee", phone="+919800000001", by=None
    )
    return invite


def _custom_role(business, archived=False):
    from apps.businesses import roles

    role = roles.create_role(
        business=business, name="Counter staff", permissions=["items.view"], by=None
    )
    if archived:
        roles.archive_role(role=role, by=None)
    return role


def _archived_role(business):
    return _custom_role(business, archived=True)


def _custom_unit(business, archived=False):
    from apps.inventory import catalogue

    unit = catalogue.create_unit(business=business, by=None, name="Tin")
    if archived:
        catalogue.archive_unit(unit=unit, by=None)
    return unit


def _archived_unit(business):
    return _custom_unit(business, archived=True)


def _item(business, archived=False):
    from apps.inventory import items
    from apps.inventory.tests.factories import unit

    item = items.create_item(business=business, by=None, name="PVC pipe", unit=unit(business))
    if archived:
        items.archive_item(item=item, by=None)
    return item


def _movement(business):
    from decimal import Decimal

    from apps.inventory import stock
    from apps.inventory.tests.factories import main_location

    item = _item(business)
    posting = stock.stock_in(
        business=business,
        by=None,
        item=item,
        location=main_location(business),
        quantity=Decimal(5),
    )
    return posting.movements[0]


def _archived_item(business):
    return _item(business, archived=True)


def _supplier(business):
    from apps.suppliers import services

    return services.create_supplier(business=business, by=None, name="Patel Hardware")


def _order(business, status="draft"):
    """A purchase order of one line: a draft, or moved on to `status`."""
    from decimal import Decimal

    from apps.businesses import services
    from apps.purchasing import orders
    from apps.purchasing.tests.factories import line, make_order

    if status == "pending_approval":
        services.set_purchase_rules(business=business, by=None, po_approval_limit=Decimal(1))
        business.refresh_from_db()
    order = make_order(business, _supplier(business), [line(_item(business), "5", "100")])
    if status == "pending_approval":
        orders.submit_for_approval(order=order, by=None)
    elif status == "sent":
        orders.mark_sent(order=order, by=None, can_approve=True)
    order.refresh_from_db()
    return order


def _pending_order(business):
    return _order(business, "pending_approval")


def _sent_order(business):
    return _order(business, "sent")


def _receipt(business):
    """A goods receipt without an order: 5 pieces, no prices, with a bill (a PDF)."""
    from decimal import Decimal

    from apps.core.uploads import Clean
    from apps.inventory.tests.factories import main_location
    from apps.purchasing import receiving

    return receiving.receive_walk_in(
        business=business,
        by=None,
        supplier=_supplier(business),
        location=main_location(business),
        arrivals=[receiving.WalkInArrival(_item(business), Decimal(5))],
        photo=Clean(b"%PDF-1.7", "pdf"),
    )


def _payment(business):
    from decimal import Decimal

    from apps.purchasing import payments

    return payments.record_payment(
        business=business, by=None, supplier=_supplier(business), amount=Decimal(500), mode="upi"
    )


def _supplier_import(business):
    """A suppliers import waiting on its preview page, with one good row."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.inventory import importing

    upload = SimpleUploadedFile("suppliers.csv", b"Supplier name\nPatel Hardware\n")
    return importing.create_job(business=business, by=None, kind="suppliers", upload=upload)


def _import_job(business):
    """An items import waiting on its preview page, with one good row."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.inventory import importing
    from apps.inventory.tests.factories import unit

    unit(business)
    upload = SimpleUploadedFile("items.csv", b"Item name,Unit\nPVC pipe,pcs\n")
    return importing.create_job(business=business, by=None, kind="items", upload=upload)


def _category(business, archived=False):
    from apps.inventory import catalogue

    category = catalogue.create_category(business=business, by=None, name="Pipes")
    if archived:
        catalogue.archive_category(category=category, by=None)
    return category


def _archived_category(business):
    return _category(business, archived=True)


def _location(business, archived=False):
    from apps.inventory import catalogue

    location = catalogue.create_location(business=business, by=None, name="Godown")
    if archived:
        catalogue.archive_location(location=location, by=None)
    return location


def _archived_location(business):
    return _location(business, archived=True)


URLS: dict[str, Spec] = {
    "accounts:login": Public(methods=("GET", "POST")),
    # POST only; signing out when not signed in is harmless.
    "accounts:logout": Public(methods=("POST",), ok_status=302),
    # Without 2FA turned on, the code page just sends you on.
    "accounts:verify": SignedIn(methods=("GET", "POST"), ok_status=302),
    "accounts:account": SignedIn(methods=("GET", "POST")),
    "accounts:change_password": SignedIn(methods=("GET", "POST")),
    "accounts:log_out_others": SignedIn(methods=("POST",), ok_status=302),
    "accounts:two_factor": SignedIn(methods=("GET", "POST")),
    # Without two-step sign-in on, these send you to turn it on.
    "accounts:recovery_codes": SignedIn(methods=("POST",), ok_status=302),
    "accounts:two_factor_off": SignedIn(methods=("GET", "POST"), ok_status=302),
    "accounts:forgot_password": Public(methods=("GET", "POST")),
    # A made-up link: "This link doesn't work".
    "accounts:new_password": Public(
        methods=("GET", "POST"), url_kwargs={"uidb64": "MQ", "token": "not-a-real-token"}
    ),
    "set_language": Public(methods=("POST",), ok_status=302),
    "businesses:switch": SignedIn(methods=("POST",), ok_status=404),  # 404: no business sent
    "businesses:activity": Tenant(perm="audit.view"),
    # A made-up token: "This invite link doesn't work" (404).
    "businesses:invite": Public(
        methods=("GET", "POST"), ok_status=404, url_kwargs={"token": "not-a-real-token"}
    ),
    "businesses:setup": Tenant(perm="settings.manage", methods=("GET", "POST")),
    "businesses:setup_hide": Tenant(perm="settings.manage", methods=("POST",), ok_status=302),
    "businesses:roles": Tenant(perm="team.manage"),
    "businesses:role_create": Tenant(perm="team.manage", methods=("GET", "POST")),
    "businesses:role_detail": TenantObject(
        perm="team.manage", methods=("GET", "POST"), make=_custom_role
    ),
    "businesses:role_archive": TenantObject(
        perm="team.manage", methods=("POST",), ok_status=302, make=_custom_role
    ),
    "businesses:role_restore": TenantObject(
        perm="team.manage", methods=("POST",), ok_status=302, make=_archived_role
    ),
    "businesses:settings": Tenant(perm="settings.manage", methods=("GET", "POST")),
    "businesses:purchase_settings": Tenant(
        perm="settings.manage", methods=("POST",), ok_status=400
    ),
    "businesses:team": Tenant(perm="team.manage"),
    "businesses:team_invite": Tenant(perm="team.manage", methods=("GET", "POST")),
    "businesses:team_member": TenantObject(perm="team.manage", make=_staff_member),
    # POSTed without a role: the form says "Choose a role" (400).
    "businesses:team_role": TenantObject(
        perm="team.manage", methods=("POST",), ok_status=400, make=_staff_member
    ),
    "businesses:team_turn_off": TenantObject(
        perm="team.manage", methods=("POST",), ok_status=302, make=_staff_member
    ),
    "businesses:team_turn_on": TenantObject(
        perm="team.manage", methods=("POST",), ok_status=302, make=_staff_member
    ),
    "businesses:team_sign_in_link": TenantObject(
        perm="team.manage", methods=("POST",), make=_staff_member
    ),
    "businesses:team_invite_cancel": TenantObject(
        perm="team.manage", methods=("POST",), ok_status=302, make=_waiting_invite
    ),
    "core:home": Tenant(perm=MEMBER),
    # Phase 3: items (items.view to look, items.manage to change; D-038)
    "inventory:item_list": Tenant(perm="items.view"),
    "inventory:item_create": Tenant(perm="items.manage", methods=("GET", "POST")),
    "inventory:item_detail": TenantObject(perm="items.view", make=_item),
    "inventory:item_edit": TenantObject(perm="items.manage", methods=("GET", "POST"), make=_item),
    "inventory:item_archive": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_item
    ),
    "inventory:item_restore": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_archived_item
    ),
    "inventory:item_history": TenantObject(perm="stock.view", make=_item),
    "inventory:item_export": Tenant(perm="items.view", url_kwargs={"file_type": "csv"}),
    # Import (items.manage; opening stock also needs stock.adjust, checked in the view)
    "inventory:import_start": Tenant(perm="items.manage", methods=("GET", "POST")),
    "inventory:import_template": Tenant(perm="items.manage", url_kwargs={"kind": "items"}),
    "inventory:import_preview": TenantObject(perm="items.manage", make=_import_job),
    "inventory:import_confirm": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_import_job
    ),
    "inventory:import_cancel": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_import_job
    ),
    "inventory:import_bad_rows": TenantObject(perm="items.manage", make=_import_job),
    # Suppliers
    "suppliers:supplier_list": Tenant(perm="suppliers.view"),
    "suppliers:supplier_create": Tenant(perm="suppliers.manage", methods=("GET", "POST")),
    "suppliers:supplier_detail": TenantObject(perm="suppliers.view", make=_supplier),
    "suppliers:supplier_edit": TenantObject(
        perm="suppliers.manage", methods=("GET", "POST"), make=_supplier
    ),
    "suppliers:supplier_archive": TenantObject(
        perm="suppliers.manage", methods=("POST",), ok_status=302, make=_supplier
    ),
    "suppliers:supplier_restore": TenantObject(
        perm="suppliers.manage", methods=("POST",), ok_status=302, make=_supplier
    ),
    "suppliers:import_start": Tenant(perm="suppliers.manage", methods=("GET", "POST")),
    "suppliers:import_template": Tenant(perm="suppliers.manage", url_kwargs={"kind": "suppliers"}),
    "suppliers:import_preview": TenantObject(perm="suppliers.manage", make=_supplier_import),
    "suppliers:import_confirm": TenantObject(
        perm="suppliers.manage", methods=("POST",), ok_status=302, make=_supplier_import
    ),
    "suppliers:import_cancel": TenantObject(
        perm="suppliers.manage", methods=("POST",), ok_status=302, make=_supplier_import
    ),
    "suppliers:import_bad_rows": TenantObject(perm="suppliers.manage", make=_supplier_import),
    # Purchase orders
    "purchasing:order_list": Tenant(perm="purchasing.po.view"),
    "purchasing:order_create": Tenant(perm="purchasing.po.manage", methods=("GET", "POST")),
    "purchasing:order_items": Tenant(perm="purchasing.po.manage"),
    "purchasing:order_totals": Tenant(perm="purchasing.po.manage", methods=("POST",)),
    "purchasing:order_detail": TenantObject(perm="purchasing.po.view", make=_order),
    "purchasing:reorder": Tenant(perm="purchasing.po.manage", methods=("GET", "POST")),
    "purchasing:order_pdf": TenantObject(perm="purchasing.po.view", make=_order),
    "purchasing:order_share": TenantObject(
        perm="purchasing.po.view", methods=("POST",), ok_status=302, make=_sent_order
    ),
    "purchasing:order_share_off": TenantObject(
        perm="purchasing.po.view", methods=("POST",), ok_status=302, make=_sent_order
    ),
    # A made-up token: "This link doesn't open an order any more" (404).
    "purchasing:shared_pdf": Public(ok_status=404, url_kwargs={"token": "not-a-real-token"}),
    # Payments. Without ?supplier= or ?order= payment_new shows the supplier picker.
    "purchasing:dues": Tenant(perm="payments.view"),
    "purchasing:payment_list": Tenant(perm="payments.view"),
    "purchasing:payment_new": Tenant(perm="payments.manage", methods=("GET", "POST")),
    "purchasing:payment_detail": TenantObject(perm="payments.view", make=_payment),
    "purchasing:payment_undo": TenantObject(
        perm="payments.manage", methods=("GET", "POST"), make=_payment
    ),
    "purchasing:supplier_account": TenantObject(perm="payments.view", make=_supplier),
    # Receiving goods. Without ?supplier= receive_new shows the supplier picker.
    "purchasing:receive_home": Tenant(perm="purchasing.receive"),
    "purchasing:receive_new": Tenant(perm="purchasing.receive", methods=("GET", "POST")),
    "purchasing:receive_items": Tenant(perm="purchasing.receive"),
    "purchasing:receive_order": TenantObject(
        perm="purchasing.receive", methods=("GET", "POST"), make=_sent_order
    ),
    "purchasing:receipt_list": Tenant(perm=("purchasing.receive", "purchasing.po.view")),
    "purchasing:receipt_detail": TenantObject(
        perm=("purchasing.receive", "purchasing.po.view"), make=_receipt
    ),
    "purchasing:receipt_bill": TenantObject(
        perm="purchasing.receive", methods=("GET", "POST"), make=_receipt
    ),
    "purchasing:receipt_photo": TenantObject(perm="prices.purchase.view", make=_receipt),
    "purchasing:receipt_undo": TenantObject(
        perm="purchasing.po.manage", methods=("GET", "POST"), make=_receipt
    ),
    "purchasing:order_edit": TenantObject(
        perm="purchasing.po.manage", methods=("GET", "POST"), make=_order
    ),
    "purchasing:order_send": TenantObject(
        perm="purchasing.po.manage", methods=("POST",), ok_status=302, make=_order
    ),
    "purchasing:order_approve": TenantObject(
        perm="purchasing.po.approve", methods=("POST",), ok_status=302, make=_pending_order
    ),
    "purchasing:order_send_back": TenantObject(
        perm="purchasing.po.approve", methods=("GET", "POST"), make=_pending_order
    ),
    "purchasing:order_cancel": TenantObject(
        perm="purchasing.po.manage", methods=("GET", "POST"), make=_sent_order
    ),
    "purchasing:order_close": TenantObject(
        perm="purchasing.po.manage", methods=("GET", "POST"), make=_sent_order
    ),
    "purchasing:order_delete": TenantObject(
        perm="purchasing.po.manage", methods=("POST",), ok_status=302, make=_order
    ),
    # Stock pages: without ?item= they show the item picker
    "inventory:stock_in": Tenant(perm="stock.adjust", methods=("GET", "POST")),
    "inventory:stock_out": Tenant(perm="stock.adjust", methods=("GET", "POST")),
    "inventory:stock_count": Tenant(perm="stock.count", methods=("GET", "POST")),
    "inventory:stock_transfer": Tenant(perm="stock.adjust", methods=("GET", "POST")),
    "inventory:movement_undo": TenantObject(
        perm="stock.count", methods=("GET", "POST"), make=_movement
    ),
    # Phase 3: units and categories (items.manage, D-038)
    "inventory:unit_list": Tenant(perm="items.manage"),
    "inventory:unit_create": Tenant(perm="items.manage", methods=("GET", "POST")),
    "inventory:unit_detail": TenantObject(
        perm="items.manage", methods=("GET", "POST"), make=_custom_unit
    ),
    "inventory:unit_archive": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_custom_unit
    ),
    "inventory:unit_restore": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_archived_unit
    ),
    "inventory:category_list": Tenant(perm="items.manage"),
    "inventory:category_create": Tenant(perm="items.manage", methods=("GET", "POST")),
    "inventory:category_detail": TenantObject(
        perm="items.manage", methods=("GET", "POST"), make=_category
    ),
    "inventory:category_archive": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_category
    ),
    "inventory:category_restore": TenantObject(
        perm="items.manage", methods=("POST",), ok_status=302, make=_archived_category
    ),
    # Locations and the stock rule: the Owner (settings.manage)
    "inventory:location_list": Tenant(perm="settings.manage"),
    "inventory:location_create": Tenant(perm="settings.manage", methods=("GET", "POST")),
    "inventory:location_detail": TenantObject(
        perm="settings.manage", methods=("GET", "POST"), make=_location
    ),
    "inventory:location_archive": TenantObject(
        perm="settings.manage", methods=("POST",), ok_status=302, make=_location
    ),
    "inventory:location_restore": TenantObject(
        perm="settings.manage", methods=("POST",), ok_status=302, make=_archived_location
    ),
    "inventory:stock_rules": Tenant(perm="settings.manage", methods=("POST",), ok_status=302),
    "core:more": Tenant(perm=MEMBER),
    "core:styleguide": Operator(),
    "operator:business_list": Operator(),
    "operator:business_create": Operator(methods=("GET", "POST")),
    "operator:business_detail": Operator(make=lambda b: {"public_id": b.public_id}),
    "operator:business_status": Operator(
        methods=("POST",), ok_status=302, make=lambda b: {"public_id": b.public_id}
    ),
    "operator:business_limit": Operator(
        methods=("POST",), ok_status=400, make=lambda b: {"public_id": b.public_id}
    ),
    "operator:owner_invite": Operator(
        methods=("POST",), ok_status=302, make=lambda b: {"public_id": b.public_id}
    ),
    "core:styleguide_toast": Operator(methods=("POST",), ok_status=204),
}

# Whole namespaces we don't list one by one. The Django admin has its own staff login
# (and gets two-factor sign-in in step 7); the harness doesn't generate tests for it.
NAMESPACES: dict[str, Spec] = {
    "admin": Operator(),
}
