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
    """A page of the active business. `perm` is a permission code or MEMBER."""

    perm: str = ""


@dataclass(frozen=True)
class TenantObject(Tenant):
    """A page about one object of the business, addressed by its public ID.

    `make(business)` creates such an object. The harness makes one in business A and
    requests it while signed in to business B: it must be 404, and the row unchanged.
    `kwargs(obj)` gives the URL's arguments (default: {"public_id": obj.public_id}).
    """

    make: Callable | None = None
    kwargs: Callable = field(default=lambda obj: {"public_id": obj.public_id})


URLS: dict[str, Spec] = {
    "accounts:login": Public(methods=("GET", "POST")),
    # POST only; signing out when not signed in is harmless.
    "accounts:logout": Public(methods=("POST",), ok_status=302),
    # Without 2FA turned on, the code page just sends you on.
    "accounts:verify": SignedIn(methods=("GET", "POST"), ok_status=302),
    "accounts:two_factor": SignedIn(methods=("GET", "POST")),
    "set_language": Public(methods=("POST",), ok_status=302),
    "businesses:switch": SignedIn(methods=("POST",), ok_status=404),  # 404: no business sent
    "businesses:activity": Tenant(perm="audit.view"),
    # A made-up token: "This invite link doesn't work" (404).
    "businesses:invite": Public(
        methods=("GET", "POST"), ok_status=404, url_kwargs={"token": "not-a-real-token"}
    ),
    "businesses:setup": Tenant(perm="settings.manage", methods=("GET", "POST")),
    "businesses:setup_hide": Tenant(perm="settings.manage", methods=("POST",), ok_status=302),
    "core:home": Tenant(perm=MEMBER),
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
