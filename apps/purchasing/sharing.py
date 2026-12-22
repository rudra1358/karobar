"""Links that open an order's PDF without signing in (brief 8.5, D-056).

    make_link()    someone presses "Make a link": one working link per order, for 30 days
    active_link()  the order's working link, if it has one
    find_link()    the supplier opens /p/<token>/: which order is it, and does it still work?
    turn_off()     someone presses "Turn off link"
    turn_off_all() the order was changed, cancelled or closed: its old PDF is out of date

How the token works. It is the link's public ID plus a signature: a short code that only
someone with our SECRET_KEY can work out (django.core.signing). Change one character and
the signature no longer matches, so nobody can guess or make up a link. Nothing secret is
saved, so a copy of the database can't be turned into working links, and the order's page
can show the same link again. The row in the database is what lets us turn a link off.

Finding a link is a tenant query made before we know the business, so it uses
scopes_disabled(), like invites: the signature is the proof.
"""

import uuid
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django_scopes import scope, scopes_disabled

from apps.businesses import audit
from apps.core import whatsapp
from apps.core.formatting import format_inr

from .models import SENT_STATUSES, PurchaseOrder, ShareLink

VALID_FOR = timedelta(days=30)
# The salt keeps these signatures apart from any other signature the app makes.
_signer = signing.Signer(salt="purchasing.share-link", sep=".")


def token_for(link: ShareLink) -> str:
    return _signer.sign(link.public_id.hex)


def _working(order: PurchaseOrder):
    return ShareLink.objects.for_business(order.business).filter(
        order=order, revoked_at=None, expires_at__gt=timezone.now()
    )


def active_link(order: PurchaseOrder) -> ShareLink | None:
    with scope(business=order.business):
        return _working(order).first()


@transaction.atomic
def make_link(*, order: PurchaseOrder, by) -> ShareLink:
    """The order's working link, made now if it has none (so a double tap makes one)."""
    business = order.business
    with scope(business=business):
        # The lock makes a second tap, or a change to the order, wait for this one.
        order = (
            PurchaseOrder.objects.for_business(business)
            .select_for_update(of=("self",))
            .select_related("business", "supplier")
            .get(pk=order.pk)
        )
        if order.status not in SENT_STATUSES:
            raise ValidationError(_("Only an order that is sent to the supplier can be shared."))
        link = _working(order).first()
        if link is not None:
            return link
        turn_off_all(order)  # one that has expired still counts as "not turned off"
        link = ShareLink.objects.create(
            business=business,
            created_by=by,
            order=order,
            expires_at=timezone.now() + VALID_FOR,
        )
        audit.record(business, by, "order.link_made", target=order, label=_label(order))
    return link


@transaction.atomic
def turn_off(*, order: PurchaseOrder, by) -> bool:
    """False if there was no working link (someone else turned it off first)."""
    business = order.business
    with scope(business=business):
        had_one = _working(order).exists()
        if turn_off_all(order) and had_one:
            audit.record(business, by, "order.link_off", target=order, label=_label(order))
            return True
    return False


def turn_off_all(order: PurchaseOrder) -> int:
    """Called with the business's scope on, inside the caller's transaction."""
    now = timezone.now()
    return (
        ShareLink.objects.for_business(order.business)
        .filter(order=order, revoked_at=None)
        .update(revoked_at=now, updated_at=now)
    )


def find_link(token: str) -> ShareLink | None:
    """The working link for this token. None for a made-up, expired or turned-off one, and
    while the business is paused: the visitor is told the same thing each time."""
    try:
        public_id = uuid.UUID(hex=_signer.unsign(token))
    except signing.BadSignature, ValueError:
        return None
    with scopes_disabled():
        link = (
            ShareLink.objects.select_related(
                "order__business", "order__supplier", "order__deliver_to"
            )
            .filter(public_id=public_id, revoked_at=None, expires_at__gt=timezone.now())
            .first()
        )
    return link if link is not None and link.order.business.is_active else None


# --- What the order's page shows --------------------------------------------------------------


def works_until(link: ShareLink) -> date:
    """The last whole day the link works, in the business's time zone."""
    zone = ZoneInfo(link.order.business.timezone)
    return link.expires_at.astimezone(zone).date() - timedelta(days=1)


def message(link: ShareLink, url: str) -> str:
    """The WhatsApp message, in the order's language: what is ordered, and the PDF."""
    order = link.order
    count = len(order.snapshot["lines"])
    with translation.override(order.language):
        lines = [
            _("Hello %(supplier)s, this is purchase order %(number)s from %(business)s.")
            % {
                "supplier": order.supplier.name,
                "number": order.number,
                "business": order.business.name,
            }
        ]
        if order.revision:
            lines.append(_("It replaces the order we sent you earlier."))
        lines.append(
            ngettext("%(count)s item, total %(total)s", "%(count)s items, total %(total)s", count)
            % {"count": count, "total": format_inr(order.grand_total)}
        )
        if order.expected_date:
            lines.append(
                _("Please deliver by %(date)s.") % {"date": f"{order.expected_date:%d/%m/%Y}"}
            )
        lines.append(
            _("PDF (opens until %(date)s): %(url)s")
            % {"date": f"{works_until(link):%d/%m/%Y}", "url": url}
        )
    return "\n".join(lines)


def page_context(request, order: PurchaseOrder) -> dict | None:
    """For the "Share with the supplier" section; None when there is nothing to share."""
    can_share = order.status in SENT_STATUSES
    link = active_link(order)
    if link is None:
        return {"can_share": True, "link": None} if can_share else None
    link.order = order  # already loaded, with its business and supplier
    url = request.build_absolute_uri(reverse("purchasing:shared_pdf", args=[token_for(link)]))
    text = message(link, url)
    phone = order.supplier.whatsapp_number
    return {
        "can_share": can_share,
        "link": link,
        "url": url,
        "until": works_until(link),
        "whatsapp": whatsapp.message_link(phone, text) if phone else whatsapp.pick_link(text),
        "has_number": bool(phone),
    }


def _label(order: PurchaseOrder) -> str:
    return f"{order.number} · {order.supplier.name}"
