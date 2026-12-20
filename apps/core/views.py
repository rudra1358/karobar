"""Views: a function that takes a request and returns a response.

Views stay thin: check permission, read input, call a service, render a template.
"""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from . import navigation


def home(request: HttpRequest) -> HttpResponse:
    """Home page. The real "Today" page arrives in Phase 6."""
    return render(request, "core/home.html")


def more(request: HttpRequest) -> HttpResponse:
    """Mobile "More" page: the sections that don't fit in the bottom bar, and the language."""
    return render(request, "core/more.html", {"more_links": navigation.more_links(request)})
