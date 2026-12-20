"""The second sign-in step, enforced for every page.

Someone who has 2FA turned on and has typed their password, but not yet a code, may
open only the code page, sign out, and switch language (views marked @otp_exempt).
Every other page sends them to the code page. Doing this in middleware, not in each
view, means a new view can't forget it.
"""

from urllib.parse import urlencode

from django.shortcuts import redirect
from django.urls import reverse


def otp_exempt(view):
    view.otp_exempt = True
    return view


class TwoFactorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = request.user
        if not user.is_authenticated or not user.two_factor_enabled:
            return None
        if user.is_verified() or getattr(view_func, "otp_exempt", False):
            return None
        query = urlencode({"next": request.get_full_path()})
        return redirect(f"{reverse('accounts:verify')}?{query}")
