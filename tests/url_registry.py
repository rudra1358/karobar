"""Every URL in the app, with who may use it.

tests/test_url_registry.py fails if a URL exists that isn't listed here, or if this file
lists a URL that no longer exists. So a new view can't be added without someone
deciding who may open it, and (from Phase 2) without the tenant-isolation harness
requesting it as the wrong business.

Add new URLs by their name: "<app namespace>:<url name>".
"""

# Who may open the URL.
PUBLIC = "public"  # anyone, logged in or not (login page, error pages, language switch)
STAFF_ONLY = "staff_only"  # operator staff only (User.is_staff): the styleguide
TENANT = "tenant"  # a logged-in member of the active business (Phase 2)
# A tenant page that takes an object's public ID. Phase 2's isolation harness requests
# each of these with business A's IDs while logged in to business B: must be 404.
TENANT_OBJECT = "tenant_object"

# Signed in; no business needed (switching business, the account page).
SIGNED_IN = "signed_in"

URLS: dict[str, str] = {
    "accounts:login": PUBLIC,
    "accounts:logout": PUBLIC,  # POST only; signing out when not signed in is harmless
    "businesses:switch": SIGNED_IN,
    "core:home": TENANT,
    "core:more": TENANT,
    "core:styleguide": STAFF_ONLY,
    "core:styleguide_toast": STAFF_ONLY,
    "set_language": PUBLIC,  # Django's built-in language switcher (POST only)
}

# Whole namespaces we don't list one by one.
NAMESPACES: dict[str, str] = {
    "admin": STAFF_ONLY,  # Django admin: its own staff login (2FA added in Phase 2)
}
