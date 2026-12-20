"""Sign in, sign out, the language switch and the "too many attempts" page.

Django ships the hard parts as class-based views (a class whose `as_view()` makes a
view function). LoginView shows the form, checks it, calls `login()` (which gives the
browser a brand-new session key, so a key planted before sign-in is useless), then
redirects to `?next=` if it points at this site, or to LOGIN_REDIRECT_URL.
"""

from django.conf import settings
from django.contrib.auth import views as auth_views
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.http import require_POST
from django.views.i18n import set_language as django_set_language

from apps.core.ratelimit import ratelimit

from . import services
from .forms import SignInForm

LOCKOUT_MINUTES = int(settings.AXES_COOLOFF_TIME.total_seconds() // 60)


# Besides axes' per-number lockout: at most 30 sign-in tries per IP per 15 minutes,
# whatever numbers are typed.
@method_decorator(ratelimit("sign-in", limit=30, window=15 * 60), name="dispatch")
class SignInView(auth_views.LoginView):
    form_class = SignInForm
    template_name = "accounts/sign_in.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)  # signs in and rotates the session key
        # "Remember this device": keep the session for 30 days. Otherwise it ends when
        # the browser is closed (0), which suits a shared shop computer.
        remember = form.cleaned_data.get("remember")
        self.request.session.set_expiry(settings.SESSION_COOKIE_AGE if remember else 0)
        # The person's saved language wins over whatever this browser had.
        services.apply_language(response, self.request.user.preferred_language)
        return response


class SignOutView(auth_views.LogoutView):
    """POST only (a link could be triggered by another site); then back to sign-in."""


@require_POST
def set_language(request: HttpRequest) -> HttpResponse:
    """Django's language switcher, plus: remember the choice on the person's account."""
    response = django_set_language(request)
    if request.user.is_authenticated:
        services.set_preferred_language(request.user, request.POST.get("language", ""))
    return response


def locked_out(request: HttpRequest, original_response=None, credentials=None) -> HttpResponse:
    """Shown by django-axes (settings.AXES_LOCKOUT_CALLABLE) after too many wrong passwords."""
    return render(request, "accounts/locked_out.html", {"minutes": LOCKOUT_MINUTES}, status=429)
