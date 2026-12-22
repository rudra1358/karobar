"""The tenant-isolation and permission harness: the Phase 2 exit criterion.

For every URL in tests/url_registry.py this file generates requests from the people who
must NOT get in, and checks they are refused in the right way:

    Tenant pages         anonymous -> sign-in; signed in with no business -> "not part of a
                         business"; member of a paused business -> "paused"; role without
                         the permission -> 403; role with it -> allowed.
    TenantObject pages   signed in to business B, asking for business A's object by GET and
                         POST -> 404, and A's row is unchanged.
    Operator pages       anonymous -> sign-in; anyone who isn't operator staff -> 404;
                         staff without two-step sign-in -> sent to set it up.
    Signed-in pages      anonymous -> sign-in.

It also checks each view is decorated with exactly what the registry says, so the
registry can't drift from the code, and that every tenant model refuses unscoped queries.
"""

import pytest
from django.apps import apps
from django.conf import settings
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse
from django_scopes import scope
from django_scopes.exceptions import ScopeError

from apps.accounts.decorators import OPERATOR
from apps.accounts.tests.factories import UserFactory, sign_in_verified
from apps.businesses import permissions, services
from apps.businesses.models import Business, Role
from apps.businesses.permissions import SystemRole
from apps.businesses.tenancy import TenantModel
from apps.businesses.tests.factories import make_business, make_member
from tests import url_registry
from tests.url_registry import MEMBER, Operator, Public, SignedIn, Tenant, TenantObject

pytestmark = pytest.mark.django_db

NOTHING_YET = "no-urls-of-this-kind-yet"


def entries(kind, where=lambda spec: True):
    """pytest parameters for registry entries of `kind`. An empty list would make pytest
    skip the test, and this project allows no skipped tests, so it becomes one explicit
    "nothing yet" case that passes."""
    found = [
        pytest.param(name, spec, id=name)
        for name, spec in url_registry.URLS.items()
        if type(spec) is kind and where(spec)
    ]
    return found or [pytest.param(None, None, id=NOTHING_YET)]


def send(client, spec, url, method=None):
    return getattr(client, method or spec.method)(url)


def signed_in(user) -> Client:
    client = Client()
    client.force_login(user)
    return client


def assert_sent_to_sign_in(response):
    assert response.status_code == 302, response.status_code
    assert response["Location"].startswith(reverse(settings.LOGIN_URL))


def make_role(business, codes) -> Role:
    with scope(business=business):
        return Role.objects.create(business=business, name=f"Test role {codes}", permissions=codes)


def member_with(business, perm):
    """A member whose role has exactly `perm` (Owner for owner-only permissions), or no
    permissions at all for MEMBER pages."""
    if perm in permissions.OWNER_ONLY:
        return make_member(business, SystemRole.OWNER)
    role = make_role(business, [] if perm == MEMBER else [perm])
    user = UserFactory()
    return services.add_member(business=business, user=user, role=role)


def url_in(business, name, spec):
    """The URL to request, and the object it points at (for TenantObject pages)."""
    if isinstance(spec, TenantObject):
        obj = spec.make(business)
        return reverse(name, kwargs=spec.kwargs(obj)), obj
    return reverse(name, kwargs=spec.url_kwargs), None


def callback_for(name: str, resolver=None, namespace=None):
    resolver = resolver or get_resolver()
    for entry in resolver.url_patterns:
        if isinstance(entry, URLResolver):
            child = (
                f"{namespace}:{entry.namespace}"
                if namespace and entry.namespace
                else (entry.namespace or namespace)
            )
            found = callback_for(name, entry, child)
            if found is not None:
                return found
        elif isinstance(entry, URLPattern):
            full = f"{namespace}:{entry.name}" if namespace else entry.name
            if full == name:
                return entry.callback
    return None


def declared_permission(callback):
    if hasattr(callback, "required_permission"):
        return callback.required_permission
    view_class = getattr(callback, "view_class", None)
    return getattr(getattr(view_class, "dispatch", None), "required_permission", None)


# --- The registry matches the code ---------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "spec"),
    [
        pytest.param(name, spec, id=name)
        for name, spec in url_registry.URLS.items()
        if isinstance(spec, Tenant | Operator)
    ],
)
def test_view_requires_what_the_registry_says(name, spec):
    expected = OPERATOR if isinstance(spec, Operator) else spec.perm
    assert declared_permission(callback_for(name)) == expected, (
        f"{name}: the view's decorator and tests/url_registry.py disagree"
    )


# --- Tenant pages ----------------------------------------------------------------------------


ALL_TENANT = entries(Tenant) + [p for p in entries(TenantObject) if p.id != NOTHING_YET]


@pytest.mark.parametrize(("name", "spec"), ALL_TENANT)
def test_tenant_page_anonymous_is_sent_to_sign_in(name, spec):
    if name is None:
        return
    url, _ = url_in(make_business(), name, spec)
    assert_sent_to_sign_in(send(Client(), spec, url))


@pytest.mark.parametrize(("name", "spec"), ALL_TENANT)
def test_tenant_page_without_a_business_is_refused(name, spec):
    if name is None:
        return
    url, _ = url_in(make_business(), name, spec)
    response = send(signed_in(UserFactory()), spec, url)
    assert response.status_code == 403
    assert "not part of a business" in response.content.decode()


@pytest.mark.parametrize(("name", "spec"), ALL_TENANT)
def test_tenant_page_of_a_paused_business_is_refused(name, spec):
    if name is None:
        return
    business = make_business()
    member = member_with(business, spec.perm[0] if isinstance(spec.perm, tuple) else spec.perm)
    url, _ = url_in(business, name, spec)
    Business.objects.filter(pk=business.pk).update(status=Business.Status.SUSPENDED)
    response = send(signed_in(member.user), spec, url)
    assert response.status_code == 403
    assert "paused" in response.content.decode()


@pytest.mark.parametrize(
    ("name", "spec"),
    entries(Tenant, lambda s: s.perm != MEMBER) + entries(TenantObject, lambda s: s.perm != MEMBER),
)
def test_tenant_page_needs_the_permission(name, spec):
    if name is None:
        return
    business = make_business()
    without = services.add_member(
        business=business, user=UserFactory(), role=make_role(business, [])
    )
    url, _ = url_in(business, name, spec)
    assert send(signed_in(without.user), spec, url).status_code == 403


@pytest.mark.parametrize(("name", "spec"), ALL_TENANT)
def test_tenant_page_opens_for_the_right_role(name, spec):
    if name is None:
        return
    # A page open to any of several permissions must open with each of them alone.
    for perm in spec.perm if isinstance(spec.perm, tuple) else (spec.perm,):
        business = make_business(name=f"With {perm}")
        member = member_with(business, perm)
        url, _ = url_in(business, name, spec)
        assert send(signed_in(member.user), spec, url).status_code == spec.ok_status, perm


def check_other_businesss_object(name, spec):
    business_a, business_b = make_business(name="A Traders"), make_business(name="B Traders")
    url, obj = url_in(business_a, name, spec)
    model = type(obj)
    before = model._base_manager.filter(pk=obj.pk).values().get()
    owner_b = signed_in(make_member(business_b, SystemRole.OWNER).user)

    for method in ("get", "post"):
        status = send(owner_b, spec, url, method).status_code
        allowed = method.upper() in spec.methods
        assert status == 404 if allowed else status in (404, 405), (method, status)
    assert model._base_manager.filter(pk=obj.pk).values().get() == before


@pytest.mark.parametrize(("name", "spec"), entries(TenantObject))
def test_another_businesss_object_is_404_and_unchanged(name, spec):
    if name is None:
        return
    check_other_businesss_object(name, spec)


@pytest.mark.urls("tests.leaky_urls")
def test_the_harness_catches_a_leaky_view():
    """Proof the check works: a view that forgets the business filter must fail it."""
    from tests.leaky_urls import SPEC

    with pytest.raises(AssertionError):
        check_other_businesss_object("leaky_role", SPEC)


# --- Operator, signed-in and public pages ----------------------------------------------------


@pytest.mark.parametrize(("name", "spec"), entries(Operator))
def test_operator_page_is_hidden_from_everyone_else(name, spec):
    if name is None:
        return
    kwargs = spec.make(make_business()) if spec.make else spec.url_kwargs
    url = reverse(name, kwargs=kwargs)
    assert_sent_to_sign_in(send(Client(), spec, url))
    assert send(signed_in(UserFactory()), spec, url).status_code == 404
    owner = make_member(make_business(), SystemRole.OWNER).user
    assert send(signed_in(owner), spec, url).status_code == 404
    staff = UserFactory(is_staff=True)
    response = send(signed_in(staff), spec, url)
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:two_factor"))
    assert send(sign_in_verified(Client(), staff), spec, url).status_code == spec.ok_status


@pytest.mark.parametrize(("name", "spec"), entries(SignedIn))
def test_signed_in_page_needs_sign_in(name, spec):
    if name is None:
        return
    url = reverse(name, kwargs=spec.url_kwargs)
    assert_sent_to_sign_in(send(Client(), spec, url))
    assert send(signed_in(UserFactory()), spec, url).status_code == spec.ok_status


@pytest.mark.parametrize(("name", "spec"), entries(Public))
def test_public_page_opens_for_anyone(name, spec):
    if name is None:
        return
    assert send(Client(), spec, reverse(name, kwargs=spec.url_kwargs)).status_code == spec.ok_status


# --- Models -----------------------------------------------------------------------------------

TENANT_MODELS = [m for m in apps.get_models() if issubclass(m, TenantModel)]


def test_there_are_tenant_models():
    assert {m.__name__ for m in TENANT_MODELS} >= {"Role", "Membership"}


@pytest.mark.parametrize("model", TENANT_MODELS, ids=lambda m: m._meta.label)
def test_tenant_model_refuses_unscoped_queries(model):
    with pytest.raises(ScopeError):
        list(model.objects.all())


def test_every_model_with_a_business_is_a_tenant_model():
    for model in apps.get_models():
        fields = {f.name: f for f in model._meta.get_fields()}
        business = fields.get("business")
        if business is not None and getattr(business, "related_model", None) is Business:
            assert issubclass(model, TenantModel), (
                f"{model._meta.label} has a business but isn't a TenantModel"
            )
