"""Every URL must be registered in tests/url_registry.py (see that file for why)."""

from django.urls import URLPattern, URLResolver, get_resolver

from tests import url_registry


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


def test_registry_uses_known_categories():
    known = {
        url_registry.PUBLIC,
        url_registry.SIGNED_IN,
        url_registry.STAFF_ONLY,
        url_registry.TENANT,
        url_registry.TENANT_OBJECT,
    }
    used = set(url_registry.URLS.values()) | set(url_registry.NAMESPACES.values())
    assert used <= known
