"""Context processors: functions whose return values are added to every template's context.

Registered in settings TEMPLATES["OPTIONS"]["context_processors"]. Keep them cheap:
they run for every page.
"""

from django.conf import settings
from django.http import HttpRequest

from . import navigation


def app(request: HttpRequest) -> dict:
    # Menus only inside a business, filtered by the person's role (navigation.py).
    return {
        "PRODUCT_NAME": settings.PRODUCT_NAME,
        "nav_primary": navigation.build(navigation.PRIMARY, request),
        "nav_bottom": navigation.build(navigation.BOTTOM, request),
    }
