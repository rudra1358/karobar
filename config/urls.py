"""The root URLconf: Django matches each request path against these patterns, top to bottom.

Each app keeps its own `urls.py`; this file only includes them.
Every new URL must also be registered in tests/url_registry.py (the test fails otherwise).
"""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

from apps.accounts.views import admin_login, set_language

# The Django admin: operator staff with two-factor sign-in only. Its own login page is
# replaced by ours (apps/accounts/views.py:admin_login).
admin.site.login = admin_login
admin.site.has_permission = lambda request: (
    request.user.is_active and request.user.is_staff and request.user.is_verified()
)

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("operator/", include("apps.operator.urls")),
    # The language switcher: POST a language code, it sets the cookie (and, when signed
    # in, saves the choice on the account).
    path("i18n/setlang/", set_language, name="set_language"),
    path("", include("apps.accounts.urls")),
    path("", include("apps.businesses.urls")),
    path("", include("apps.inventory.urls")),
    path("", include("apps.suppliers.urls")),
    path("", include("apps.purchasing.urls")),
    path("", include("apps.core.urls")),
]

# Our 500 page shows the request's reference code. 400, 403 and 404 use Django's own
# handlers with our templates (templates/400.html and so on).
handler500 = "apps.core.errors.server_error"
