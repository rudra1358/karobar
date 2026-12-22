"""Every URL must be registered in tests/url_registry.py (see that file for why)."""

from django.urls import URLPattern, URLResolver, get_resolver

from apps.businesses import permissions
from tests import url_registry
from tests.url_registry import MEMBER, Spec, Tenant, TenantObject


def iter_url_names(resolver=None, namespace=None):
    """Yield (full_name, route, namespace) for every pattern, e.g. ("core:home", "", "core")."""
    resolver = resolver or get_resolver()
    for entry in resolver.url_patterns:
        if isinstance(entry, URLResolver):
            child_ns = entry.namespace or namespace
            if namespace and entry.namespace:
                child_ns = f"{namespace}:{entry.namespace}"
            yield from iter_url_names(entry, child_ns)
        elif isinstance(entry, URLPattern):
            name = f"{namespace}:{entry.name}" if namespace and entry.name else entry.name
            yield name, str(entry.pattern), namespace


def is_registered(name: str) -> bool:
    if name in url_registry.URLS:
        return True
    top_namespace = name.split(":", 1)[0] if ":" in name else None
    return top_namespace in url_registry.NAMESPACES


def test_every_url_has_a_name():
    # Patterns inside a namespace registered as a whole (the Django admin) may be unnamed.
    unnamed = [
        route
        for name, route, namespace in iter_url_names()
        if not name and (namespace or "").split(":")[0] not in url_registry.NAMESPACES
    ]
    assert not unnamed, f"Give these URL patterns a name=...: {unnamed}"


def test_every_url_is_registered():
    missing = sorted({name for name, _, _ in iter_url_names() if name and not is_registered(name)})
    assert not missing, (
        f"Register these URLs in tests/url_registry.py with who may use them: {missing}"
    )


def test_registry_has_no_stale_entries():
    existing = {name for name, _, _ in iter_url_names()}
    stale = sorted(set(url_registry.URLS) - existing)
    assert not stale, f"These URLs no longer exist; remove them from the registry: {stale}"


def test_registry_entries_are_specs():
    specs = list(url_registry.URLS.values()) + list(url_registry.NAMESPACES.values())
    assert all(isinstance(spec, Spec) for spec in specs)


def test_every_tenant_url_names_a_permission():
    for name, spec in url_registry.URLS.items():
        if isinstance(spec, Tenant):
            assert spec.perm == MEMBER or permissions.ALL_CODES.issuperset(
                spec.perm if isinstance(spec.perm, tuple) else (spec.perm,)
            ), f"{name}: Tenant(perm=...) must be MEMBER or a code from permissions.py"


def test_every_object_url_can_make_an_object():
    for name, spec in url_registry.URLS.items():
        if isinstance(spec, TenantObject):
            assert spec.make is not None, f"{name}: TenantObject needs make=<factory>"
