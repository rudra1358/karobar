"""Sign in, sign out, two-step codes, forgotten passwords, the language switch and the
"too many attempts" page.

Django ships the hard parts as class-based views (a class whose `as_view()` makes a
view function). LoginView shows the form, checks it, calls `login()` (which gives the
browser a brand-new session key, so a key planted before sign-in is useless), then
redirects to `?next=` if it points at this site, or to LOGIN_REDIRECT_URL.
"""

import logging
from smtplib import SMTPException
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import redirect, render, resolve_url
from django.urls import reverse, reverse_lazy
from django.utils import translation
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django.views.i18n import set_language as django_set_language

from apps.core.ratelimit import ratelimit

from . import services, two_factor
from .forms import (
    ChangePasswordForm,
    CodeForm,
    ConfirmPasswordForm,
    ForgotPasswordForm,
    NewPasswordForm,
    ProfileForm,
    SignInForm,
)
from .middleware import otp_exempt
from .models import User
from .tokens import new_password_tokens

logger = logging.getLogger(__name__)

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

    def get_success_url(self):
        url = super().get_success_url()
        if self.request.user.two_factor_enabled:
            # Password is right; now the code (TwoFactorMiddleware would send them anyway).
            return f"{reverse('accounts:verify')}?{urlencode({'next': url})}"
        return url


@method_decorator(otp_exempt, name="dispatch")
class SignOutView(auth_views.LogoutView):
    """POST only (a link could be triggered by another site); then back to sign-in."""


@otp_exempt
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


# --- Two-factor sign-in ----------------------------------------------------------------


def _user_key(request: HttpRequest) -> str:
    return f"user:{request.user.pk}"


@otp_exempt
@login_required
@ratelimit("2fa-verify", limit=10, window=15 * 60, key=_user_key)
def verify(request: HttpRequest) -> HttpResponse:
    """The second sign-in step: the code from the app, or a recovery code."""
    next_url = _safe_next(request) or resolve_url(settings.LOGIN_REDIRECT_URL)
    if not request.user.two_factor_enabled or request.user.is_verified():
        return redirect(next_url)
    form = CodeForm(
        request.POST or None,
        check=lambda code: two_factor.verify(request, code),
        wrong_message=_(
            "That code didn't work. Codes change every 30 seconds: use the newest one."
        ),
    )
    if request.method == "POST" and form.is_valid():
        return redirect(next_url)
    return render(request, "accounts/verify.html", {"form": form, "next": next_url})


@login_required
def two_factor_setup(request: HttpRequest) -> HttpResponse:
    """Turn on two-factor sign-in: scan the QR code, type the first code, save the
    recovery codes. Required for operator staff.

    Someone who already has 2FA and hasn't typed a code this session never gets here:
    TwoFactorMiddleware sends them to the code page first. So a stolen password alone
    can't replace their authenticator app.
    """
    user = request.user
    if request.method == "POST":
        device = two_factor.pending_device(user)
        if device is None:  # set-up was restarted in another tab: show a fresh QR code
            return redirect(request.get_full_path())
        codes: list[str] = []

        def check(code: str) -> bool:
            codes.extend(two_factor.confirm_setup(request, device, code) or [])
            return bool(codes)

        form = CodeForm(
            request.POST,
            check=check,
            wrong_message=_(
                "That code didn't work. Check the app shows %(product)s, then type the newest code."
            )
            % {"product": settings.PRODUCT_NAME},
        )
        if form.is_valid():
            next_url = _safe_next(request) or resolve_url(settings.LOGIN_REDIRECT_URL)
            return render(
                request, "accounts/recovery_codes.html", {"codes": codes, "next": next_url}
            )
    else:
        if user.two_factor_enabled and "again" not in request.GET:
            return render(
                request,
                "accounts/two_factor_on.html",
                {"codes_left": two_factor.recovery_codes_left(user)},
            )
        device = two_factor.start_setup(user)
        form = CodeForm()
    return render(
        request,
        "accounts/two_factor_setup.html",
        {
            "form": form,
            "qr": two_factor.qr_svg(device, _("QR code for your authenticator app")),
            "key": two_factor.setup_key(device),
            "next": _safe_next(request),
        },
    )


def _safe_next(request: HttpRequest) -> str:
    """?next= or POSTed next, only if it points at this site."""
    candidate = request.POST.get("next") or request.GET.get("next") or ""
    if candidate and url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return candidate
    return ""


def admin_login(request: HttpRequest) -> HttpResponse:
    """The Django admin's own login page, replaced: everyone signs in on our page, and
    staff must have two-factor sign-in before the admin opens."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not request.user.is_staff:
        raise Http404
    query = urlencode({"next": request.GET.get("next", "/")})
    if not request.user.two_factor_enabled:
        return redirect(f"{reverse('accounts:two_factor')}?{query}")
    return redirect(f"{reverse('accounts:verify')}?{query}")


# --- Forgotten password, new password -------------------------------------------------------


@method_decorator(otp_exempt, name="dispatch")
@method_decorator(ratelimit("forgot-password", limit=5, window=15 * 60), name="dispatch")
class ForgotPasswordView(auth_views.PasswordResetView):
    """ "Forgot your password?": email a link to choose a new one.

    The page says the same thing whether or not an account uses the email, so it can't be
    used to find out who has an account. Staff without an email ask their owner for a
    sign-in link instead (Team page).
    """

    form_class = ForgotPasswordForm
    template_name = "accounts/forgot_password.html"
    subject_template_name = "accounts/email/new_password_subject.txt"
    email_template_name = "accounts/email/new_password.txt"
    token_generator = new_password_tokens
    extra_email_context = {"PRODUCT_NAME": settings.PRODUCT_NAME}  # no request in emails
    success_url = reverse_lazy("accounts:forgot_password")  # unused: we show "sent" here

    def form_valid(self, form):
        try:
            super().form_valid(form)  # sends the email, if the address has an account
        except (SMTPException, OSError) as error:
            # Only the error's type: its text can contain the email address.
            logger.error("Couldn't send a new-password email (%s)", type(error).__name__)
            form.add_error(
                None, _("The email couldn't be sent just now. Try again in a few minutes.")
            )
            return self.form_invalid(form)
        return self.render_to_response(self.get_context_data(form=form, sent=True))


@method_decorator(otp_exempt, name="dispatch")
@method_decorator(
    ratelimit("new-password", limit=30, window=15 * 60, methods=("GET", "POST")), name="dispatch"
)
class NewPasswordView(auth_views.PasswordResetConfirmView):
    """Choose a new password from a link (email, or WhatsApp from the owner).

    Django checks the token, then moves it from the URL into the session and redirects to
    .../set-password/, so the token doesn't stay in the address bar or browser history.
    After saving, the person is signed in; other devices are signed out, because their
    sessions were tied to the old password.
    """

    form_class = NewPasswordForm
    template_name = "accounts/new_password.html"
    token_generator = new_password_tokens
    post_reset_login = True
    post_reset_login_backend = "apps.accounts.backends.PhoneOrEmailBackend"
    success_url = reverse_lazy("core:home")

    def form_valid(self, form):
        response = super().form_valid(form)
        with translation.override(form.user.preferred_language):
            messages.success(self.request, _("Your new password is saved."))
        services.apply_language(response, form.user.preferred_language)
        return response


# --- Your account ----------------------------------------------------------------------------


@login_required
def account(request: HttpRequest) -> HttpResponse:
    """Your name, email and language; links to password and two-step sign-in."""
    user = request.user
    form = ProfileForm(request.POST or None, instance=User.objects.get(pk=user.pk))
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        services.update_profile(
            user,
            full_name=data["full_name"],
            email=data["email"],
            preferred_language=data["preferred_language"],
        )
        # The next page is in the language just chosen, so the message is too.
        with translation.override(data["preferred_language"]):
            messages.success(request, _("Your details are saved."))
        response = redirect("accounts:account")
        services.apply_language(response, data["preferred_language"])
        return response
    return render(request, "accounts/account.html", {"form": form})


@login_required
@ratelimit("change-password", limit=10, window=15 * 60, key=_user_key)
def change_password(request: HttpRequest) -> HttpResponse:
    form = ChangePasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        # The session's fingerprint includes the password: store the new one, so this
        # device stays signed in. Other devices are signed out.
        update_session_auth_hash(request, user)
        messages.success(
            request, _("Your password is changed. Other devices have been signed out.")
        )
        return redirect("accounts:account")
    return render(request, "accounts/change_password.html", {"form": form})


@login_required
@require_POST
def log_out_others(request: HttpRequest) -> HttpResponse:
    services.log_out_other_devices(request.user, request)
    messages.success(request, _("You are signed out on every other phone and computer."))
    return redirect("accounts:account")


@login_required
@require_POST
def recovery_codes(request: HttpRequest) -> HttpResponse:
    """New recovery codes; the old ones stop working. TwoFactorMiddleware has already made
    sure this session typed a code, so a stolen password alone can't get here."""
    if not request.user.two_factor_enabled:
        return redirect("accounts:two_factor")
    codes = two_factor.new_recovery_codes(request.user)
    return render(
        request,
        "accounts/recovery_codes.html",
        {"codes": codes, "next": reverse("accounts:account")},
    )


@login_required
def two_factor_off(request: HttpRequest) -> HttpResponse:
    """Turn off two-step sign-in, after typing the password. Not for operator staff, who
    must use it."""
    user = request.user
    if not user.two_factor_enabled or user.is_staff:
        return redirect("accounts:two_factor")
    form = ConfirmPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        two_factor.turn_off(user)  # also signs out every other device
        user.refresh_from_db()
        update_session_auth_hash(request, user)  # ...but not this one
        messages.success(request, _("Two-step sign-in is off."))
        return redirect("accounts:account")
    return render(request, "accounts/two_factor_off.html", {"form": form})
