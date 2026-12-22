"""The audit log: who did what in a business, and when (brief Section 8.10).

Services call `record(...)` inside their transaction, so an action and its log entry are
saved together or not at all. Views never call it directly.

What is never recorded: passwords, tokens, invite links, 2FA codes. `record` refuses any
change whose field name looks like one of those.
"""

from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from apps.accounts.models import Language
from apps.core.formatting import format_inr
from apps.core.request_id import current_client
from apps.gst.states import get_state

from .models import AuditEvent
from .permissions import BY_CODE, SystemRole

# Every action, with the sentence shown in the Activity log. %(target)s is the person,
# role or thing acted on, as it was named at the time.
ACTIONS = {
    "business.created": _("Created the business"),
    "business.updated": _("Changed the business details"),
    "business.suspended": _("Paused the business"),
    "business.reactivated": _("Turned the business back on"),
    "business.member_limit": _("Changed the team size limit"),
    "member.added": _("Added %(target)s to the team"),
    "member.reactivated": _("Turned %(target)s back on"),
    "member.deactivated": _("Turned off %(target)s"),
    "member.role_changed": _("Changed the role of %(target)s"),
    "member.setup_link": _("Made a sign-in link for %(target)s"),
    "invite.created": _("Invited %(target)s"),
    "invite.revoked": _("Cancelled the invite for %(target)s"),
    "invite.accepted": pgettext_lazy("audit", "%(target)s joined using an invite"),
    "role.created": _("Created the role %(target)s"),
    "role.updated": _("Changed the role %(target)s"),
    "role.archived": _("Archived the role %(target)s"),
    "role.restored": _("Restored the role %(target)s"),
    "item.created": _("Added the item %(target)s"),
    "item.updated": _("Changed the item %(target)s"),
    "item.archived": _("Archived the item %(target)s"),
    "item.restored": _("Restored the item %(target)s"),
    "stock.in": _("Recorded stock in: %(target)s"),
    "stock.opening": _("Recorded opening stock: %(target)s"),
    "stock.out": _("Recorded stock out: %(target)s"),
    "stock.count": _("Corrected the count of %(target)s"),
    "stock.transfer": _("Moved %(target)s to another location"),
    "stock.undo": _("Undid a stock entry for %(target)s"),
    "stock.repaired": _("Repaired the stock balance of %(target)s"),
    "import.items": _("Imported items from %(target)s"),
    "import.opening_stock": _("Imported opening stock from %(target)s"),
    "unit.created": _("Added the unit %(target)s"),
    "unit.updated": _("Changed the unit %(target)s"),
    "unit.archived": _("Archived the unit %(target)s"),
    "unit.restored": _("Restored the unit %(target)s"),
    "category.created": _("Added the category %(target)s"),
    "category.updated": _("Changed the category %(target)s"),
    "category.archived": _("Archived the category %(target)s"),
    "category.restored": _("Restored the category %(target)s"),
    "location.created": _("Added the location %(target)s"),
    "location.updated": _("Changed the location %(target)s"),
    "location.archived": _("Archived the location %(target)s"),
    "location.restored": _("Restored the location %(target)s"),
    "supplier.created": _("Added the supplier %(target)s"),
    "supplier.updated": _("Changed the supplier %(target)s"),
    "supplier.archived": _("Archived the supplier %(target)s"),
    "supplier.restored": _("Restored the supplier %(target)s"),
    "import.suppliers": _("Imported suppliers from %(target)s"),
    "order.created": _("Made a draft order: %(target)s"),
    "order.changed": _("Changed the order %(target)s"),
    "order.revised": _("Revised the order %(target)s"),
    "order.deleted": _("Deleted the draft order %(target)s"),
    "order.submitted": _("Sent the order %(target)s for approval"),
    "order.approved": _("Approved the order %(target)s"),
    "order.sent_back": _("Sent back the order %(target)s"),
    "order.sent": _("Sent the order %(target)s to the supplier"),
    "order.link_made": _("Made a link to the PDF of the order %(target)s"),
    "order.link_off": _("Turned off the link to the PDF of the order %(target)s"),
    "receipt.created": _("Received goods: %(target)s"),
    "receipt.bill_changed": _("Changed the bill details of %(target)s"),
    "receipt.undone": _("Undid the goods receipt %(target)s"),
    "payment.created": _("Recorded a payment: %(target)s"),
    "payment.undone": _("Undid the payment %(target)s"),
    "order.cancelled": _("Cancelled the order %(target)s"),
    "order.closed": _("Closed the order %(target)s short"),
}

_SECRET_WORDS = ("password", "token", "secret", "otp", "recovery")


def record(business, actor, action: str, *, target=None, label: str = "", changes=None):
    """Write one audit event. `target` is any model with a public_id (or None)."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown audit action {action!r}; add it to audit.ACTIONS.")
    changes = changes or {}
    for field in changes:
        if any(word in field.lower() for word in _SECRET_WORDS):
            raise ValueError(f"Audit changes must not include secrets ({field!r}).")
    ip, user_agent = current_client()
    return AuditEvent.objects.create(
        business=business,
        created_by=actor,
        action=action,
        target_type=target._meta.model_name if target is not None else "",
        target_id=getattr(target, "public_id", None),
        target_label=label or (str(target) if target is not None else ""),
        changes=changes,
        ip_address=ip or None,
        user_agent=user_agent,
    )


def change_lines(event: AuditEvent) -> list[str]:
    """Changes as short sentences: "Role: Staff → Manager"."""
    lines = []
    for field, (before, after) in event.changes.items():
        label = str(_FIELD_LABELS.get(field, field))
        before, after = _show(field, before), _show(field, after)
        if before and after:
            lines.append(f"{label}: {before} → {after}")
        elif before:
            lines.append(f"{label}: {before} → —")
        else:
            lines.append(f"{label}: {after}")
    return lines


_FIELD_LABELS = {
    "role": _("Role"),
    "max_members": _("Team size"),
    "name": _("Business name"),
    "legal_name": _("Legal name"),
    "gst_registered": _("GST registered"),
    "gstin": _("GSTIN"),
    "state": _("State"),
    "city": _("City or town"),
    "address": _("Address"),
    "pin_code": _("PIN code"),
    "phone": _("Phone"),
    "email": _("Email"),
    "default_language": _("Language of the business"),
    "role_name": _("Role name"),
    "item_name": _("Item name"),
    "supplier_name": _("Supplier name"),
    "preferred_supplier": _("Usual supplier"),
    "order_total": _("Order total"),
    "revision": _("Revision"),
    "order_number": _("Order number"),
    "payment_mode": _("How it was paid"),
    "lines": _("Items"),
    "over_reason": _("Why more came than was ordered"),
    "bill_number": _("Bill or challan number"),
    "bill_date": _("Bill date"),
    "bill_amount": _("Bill amount"),
    "bill_photo": _("Photo of the bill added"),
    "reason": _("Reason"),
    "contact_person": _("Contact person"),
    "whatsapp": _("WhatsApp number"),
    "registration": _("GST registration"),
    "pan": _("PAN"),
    "payment_days": _("Payment terms (days)"),
    "opening_balance": _("Amount owed at the start"),
    "local_name": _("Name in Gujarati or Hindi"),
    "code": _("Item code"),
    "category": _("Category"),
    "unit": _("Unit"),
    "hsn_code": _("HSN code"),
    "gst_rate": _("GST rate"),
    "purchase_price": _("Usual purchase price"),
    "reorder_level": _("Reorder level"),
    "reorder_quantity": _("Usual order quantity"),
    "notes": _("Notes"),
    "quantity": _("Quantity"),
    "rows_added": _("Rows added"),
    "rows_skipped": _("Rows skipped"),
    "list_name": _("Name"),
    "symbol": _("Short name"),
    "allows_decimal": _("Part quantities allowed"),
    "allow_negative_stock": _("Allow stock below zero"),
    "po_prefix": _("Start of purchase order numbers"),
    "grn_prefix": _("Start of goods receipt numbers"),
    "po_approval_limit": _("Orders that need approval"),
    "allow_over_receiving": _("Allow receiving more than ordered"),
    "round_off_totals": _("Round order totals"),
    "po_terms": _("Purchase order terms"),
    "location": _("Location"),
    "added": _("Now allowed"),
    "removed": _("No longer allowed"),
}


def _show(field: str, value) -> str:
    if value is None or value == "":
        return ""
    if field in ("added", "removed"):  # permission codes, shown as what they allow
        return ", ".join(str(BY_CODE[c].label) if c in BY_CODE else c for c in value)
    if isinstance(value, bool):
        return str(_("Yes") if value else _("No"))
    if field == "role" and value in SystemRole.LABELS:
        return str(SystemRole.LABELS[value])
    if field == "state" and (state := get_state(value)):
        return str(state.name)
    if field in ("po_approval_limit", "opening_balance", "order_total", "bill_amount"):
        return format_inr(value)
    if field == "payment_mode":
        from apps.purchasing.models import PaymentMode

        return str(dict(PaymentMode.choices).get(value, value))
    if field == "registration":
        from apps.suppliers.models import Registration

        return str(dict(Registration.choices).get(value, value))
    if field == "default_language":
        return str(dict(Language.choices).get(value, value))
    return str(value)


def describe(event: AuditEvent) -> str:
    """The event as a sentence in the current language."""
    text = ACTIONS.get(event.action)
    if text is None:
        return event.action
    return str(text) % {"target": event.target_label}
