"""Two-factor sign-in (2FA): a password plus a 6-digit code from an app on the phone.

Built on django-otp. Each person can have:
- one TOTP device: the authenticator app (Google Authenticator, Microsoft Authenticator,
  ...). It shares a secret key with us; every 30 seconds both sides compute the same
  6-digit code from the key and the time. The key reaches the app through a QR code.
- one static device: 10 one-time recovery codes for when the phone is lost.

After the password, a person with 2FA must enter a code before any page opens
(middleware.TwoFactorMiddleware). django-otp then remembers in the session which device
was used: `request.user.is_verified()` is True.

2FA is required for operator staff (Rudra) and optional for everyone else.
"""

import base64
import re
import secrets

import segno
from django.db import transaction
from django.utils.html import escape
from django_otp import login as otp_login
from django_otp.plugins.otp_static.models import StaticDevice, StaticToken
from django_otp.plugins.otp_totp.models import TOTPDevice

from . import services
from .models import User

RECOVERY_CODES = 10
# No 0/O, 1/I/L: the codes are written on paper and typed back.
_CODE_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"


def start_setup(user: User) -> TOTPDevice:
    """A new, unconfirmed authenticator device (replacing any half-finished one)."""
    TOTPDevice.objects.filter(user=user, confirmed=False).delete()
    return TOTPDevice.objects.create(user=user, name="Authenticator app", confirmed=False)


def pending_device(user: User) -> TOTPDevice | None:
    return TOTPDevice.objects.filter(user=user, confirmed=False).order_by("-id").first()


def setup_key(device: TOTPDevice) -> str:
    """The secret as letters, for typing into the app when the QR code can't be scanned:
    "ABCD EFGH IJKL ..." (base32, the format authenticator apps expect)."""
    text = base64.b32encode(device.bin_key).decode().rstrip("=")
    return " ".join(text[i : i + 4] for i in range(0, len(text), 4))


def qr_svg(device: TOTPDevice, label: str) -> str:
    """The QR code as an inline <svg>: drawn on the server, so no script and no image
    service ever sees the secret."""
    svg = segno.make(device.config_url, error="m").svg_inline(
        scale=5, border=3, dark="#0b1220", light="#ffffff"
    )
    return svg.replace("<svg ", f'<svg role="img" aria-label="{escape(label)}" ', 1)


def _clean(code: str) -> str:
    return re.sub(r"[\s-]", "", code or "").lower()


@transaction.atomic
def confirm_setup(request, device: TOTPDevice, code: str) -> list[str] | None:
    """Check the first code from the app. On success: 2FA is on, this session counts as
    verified, and the new recovery codes are returned (shown once, never stored in
    readable form anywhere else). None if the code is wrong."""
    device = TOTPDevice.objects.select_for_update().get(pk=device.pk)
    if not device.verify_token(_clean(code)):
        return None
    TOTPDevice.objects.filter(user=device.user, confirmed=True).delete()
    device.confirmed = True
    device.save(update_fields=["confirmed"])
    user = device.user
    user.two_factor_enabled = True
    user.save(update_fields=["two_factor_enabled"])
    codes = new_recovery_codes(user)
    otp_login(request, device)
    return codes


@transaction.atomic
def new_recovery_codes(user: User) -> list[str]:
    """Replace the recovery codes with 10 new ones; the old ones stop working."""
    device, _ = StaticDevice.objects.get_or_create(
        user=user, defaults={"name": "Recovery codes", "confirmed": True}
    )
    device.token_set.all().delete()
    codes = [
        "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8)) for _ in range(RECOVERY_CODES)
    ]
    StaticToken.objects.bulk_create(StaticToken(device=device, token=c) for c in codes)
    return [f"{c[:4]}-{c[4:]}" for c in codes]


def recovery_codes_left(user: User) -> int:
    return StaticToken.objects.filter(device__user=user, device__confirmed=True).count()


@transaction.atomic
def verify(request, code: str) -> bool:
    """The second sign-in step: a 6-digit app code, or a recovery code (used up)."""
    user, text = request.user, _clean(code)
    if re.fullmatch(r"\d{6}", text):
        devices = TOTPDevice.objects.filter(user=user, confirmed=True)
    else:
        devices = StaticDevice.objects.filter(user=user, confirmed=True)
    # Locking the device row stops the same code being accepted twice at once.
    for device in devices.select_for_update():
        if device.verify_token(text):
            otp_login(request, device)
            return True
    return False


@transaction.atomic
def turn_off(user: User) -> None:
    """Remove the app and the recovery codes, and sign out every session (used by the
    `reset_2fa` command when someone has lost their phone and their codes)."""
    TOTPDevice.objects.filter(user=user).delete()
    StaticDevice.objects.filter(user=user).delete()
    user.two_factor_enabled = False
    user.save(update_fields=["two_factor_enabled"])
    services.log_out_other_devices(user)
