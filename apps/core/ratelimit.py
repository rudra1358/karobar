"""A small rate limiter: "at most N tries per window" for pages people could hammer.

django-axes already locks out wrong passwords per number and IP. This limiter covers
the rest: many sign-in tries across different numbers from one IP, and (from later
steps) invite, setup-link and password-reset pages.

Counts live in Django's cache. In production the cache is the database
(settings.CACHES), so every gunicorn worker sees the same counts. Keys are hashed, so
the cache table never holds a raw IP address or phone number.

The window is fixed (for example 14:00-14:15), which is simple and good enough here:
someone can at most double the limit by timing requests around a window's edge.
"""

import hashlib
import time
from collections.abc import Callable
from functools import wraps

from django.core.cache import cache
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def client_ip(request: HttpRequest) -> str:
    """The visitor's IP address. Behind the host's proxy this will read the proxy header
    instead (Phase 8); django-axes uses this same function, so both stay in step."""
    return request.META.get("REMOTE_ADDR", "")


def hit(scope: str, key: str, *, limit: int, window: int) -> bool:
    """Count one try for `key` in `scope`. True while the count is within the limit."""
    digest = hashlib.sha256(f"{scope}:{key}".encode()).hexdigest()[:32]
    bucket = int(time.time() // window)
    cache_key = f"rl:{scope}:{digest}:{bucket}"
    if cache.add(cache_key, 1, timeout=window):
        return True
    try:
        count = cache.incr(cache_key)
    except ValueError:  # expired between add() and incr()
        cache.set(cache_key, 1, timeout=window)
        count = 1
    return count <= limit


def too_many_requests(request: HttpRequest) -> HttpResponse:
    return render(request, "429.html", status=429)


def ratelimit(
    scope: str,
    *,
    limit: int,
    window: int,
    key: Callable[[HttpRequest], str] = client_ip,
    methods: tuple[str, ...] = ("POST",),
):
    """View decorator: answer 429 "Too many tries" once `key` goes over `limit` per
    `window` seconds. Only the listed methods count, so reading a page is never limited."""

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if request.method in methods and not hit(
                scope, key(request), limit=limit, window=window
            ):
                return too_many_requests(request)
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
