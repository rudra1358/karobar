"""Context processors: functions whose return values are added to every template's context.

Registered in settings TEMPLATES["OPTIONS"]["context_processors"]. Keep them cheap:
they run for every page.
"""

from django.conf import settings
from django.http import HttpRequest

from . import navigation


def app(request: HttpRequest) -> dict:
    # No menus before sign-in: the sign-in page shows only the form and the languages.
    signed_in = request.user.is_authenticated
    return {
        "PRODUCT_NAME": settings.PRODUCT_NAME,
        "nav_primary": navigation.build(navigation.PRIMARY, request) if signed_in else [],
        "nav_bottom": navigation.build(navigation.BOTTOM, request) if signed_in else [],
    }
