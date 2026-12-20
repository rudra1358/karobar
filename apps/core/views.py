"""Views: a function that takes a request and returns a response.

Views stay thin: check permission, read input, call a service, render a template.
"""

import json

from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts.decorators import staff_required

from . import navigation, styleguide_data
from .forms import StyleguideDemoForm


@login_required
def home(request: HttpRequest) -> HttpResponse:
    """Home page. The real "Today" page arrives in Phase 6."""
    return render(request, "core/home.html")


@login_required
def more(request: HttpRequest) -> HttpResponse:
    """Mobile "More" page: the sections that don't fit in the bottom bar, and the language."""
    return render(request, "core/more.html", {"more_links": navigation.more_links(request)})


@staff_required
def styleguide(request: HttpRequest) -> HttpResponse:
    """Every design token and component, in the active language. Operator staff only.

    The stock table is a template *partial* ({% partialdef %}): when htmx asks for just
    that part (?partial=stock-table), we render only it, not the whole page.
    """
    ctx = styleguide_data.context()
    if request.headers.get("HX-Request") and request.GET.get("partial") == "stock-table":
        return render(request, "core/styleguide.html#stock-table", ctx)
    ctx["empty_form"] = StyleguideDemoForm()
    ctx["invalid_form"] = StyleguideDemoForm(
        data=styleguide_data.INVALID_DEMO_DATA, auto_id="err_%s"
    )
    ctx["invalid_form"].is_valid()  # runs validation so the errors are filled in
    return render(request, "core/styleguide.html", ctx)


@staff_required
@require_POST
def styleguide_toast(request: HttpRequest) -> HttpResponse:
    """htmx demo: no page change, just a toast. The HX-Trigger header tells htmx to fire a
    "showToast" event, which static/js/toasts.js turns into a toast."""
    response = HttpResponse(status=204)
    message = str(_("Order saved as draft."))
    # json.dumps escapes Gujarati and Hindi as \\u0a.. so the header stays plain ASCII.
    response["HX-Trigger"] = json.dumps({"showToast": {"message": message, "kind": "ok"}})
    return response
