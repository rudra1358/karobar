"""The root URLconf: Django matches each request path against these patterns, top to bottom.

Each app keeps its own `urls.py`; this file only includes them.
Every new URL must also be registered in tests/url_registry.py (the test fails otherwise).
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    # Django's language switcher view: POST a language code, it sets the cookie.
    path("i18n/", include("django.conf.urls.i18n")),
    path("", include("apps.core.urls")),
]
