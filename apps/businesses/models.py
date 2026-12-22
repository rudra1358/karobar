"""Businesses (the tenants), their roles, and who belongs to which business.

    User ──< Membership >── Business
                 │
                Role  (Owner, Manager, Staff, Accountant, or a custom one)

A person (User) can belong to several businesses, with one role in each: an
accountant might keep the books for three shops. The Membership row says "this
person, in this business, with this role".

Rules that involve more than one row (always one active Owner; a role must belong to
the same business as the membership) live in services.py, not here.
"""

import re
import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from phonenumber_field.modelfields import PhoneNumberField

from apps.accounts.models import Language
from apps.gst.gstin import validate_gstin
from apps.gst.states import state_choices

from . import permissions
from .tenancy import TenantModel

PIN_CODE = RegexValidator(
    re.compile(r"^[1-9]\d{5}$"), _("A PIN code has 6 digits and doesn't start with 0.")
)
# "PO" in PO/2026-27/0001. No "/": it separates the parts of the number.
DOC_PREFIX = RegexValidator(
    re.compile(r"^[A-Za-z0-9-]{1,10}$"),
    _("Use up to 10 letters, digits or dashes, like PO or SG-PO."),
)


class Business(models.Model):
    """One shop, wholesaler or workshop. Every tenant row points to one of these."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Waiting for approval")
        ACTIVE = "active", _("Active")
        SUSPENDED = "suspended", _("Paused")
        CLOSING = "closing", _("Closing")

    public_id = models.UUIDField(default=uuid.uuid7, unique=True, editable=False)
    name = models.CharField(_("business name"), max_length=120)
    legal_name = models.CharField(
        _("legal name"), max_length=160, blank=True, help_text=_("As on the GST certificate.")
    )
    phone = PhoneNumberField(_("phone"), blank=True)
    email = models.EmailField(_("email"), blank=True)
    address = models.TextField(_("address"), blank=True)
    city = models.CharField(_("city or town"), max_length=80, blank=True)
    state = models.CharField(_("state"), max_length=2, choices=state_choices, blank=True)
    pin_code = models.CharField(_("PIN code"), max_length=6, blank=True, validators=[PIN_CODE])
    gst_registered = models.BooleanField(_("GST registered"), default=False)
    gstin = models.CharField(_("GSTIN"), max_length=15, blank=True)
    timezone = models.CharField(max_length=40, default="Asia/Kolkata")
    default_language = models.CharField(
        _("default language"), max_length=5, choices=Language.choices, default=Language.ENGLISH
    )
    # April for almost everyone (the Indian financial year), kept as a setting.
    financial_year_start_month = models.PositiveSmallIntegerField(default=4)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    max_members = models.PositiveSmallIntegerField(
        default=10, help_text="Plan limit, set by the operator."
    )
    # First-login setup (apps/businesses/setup.py). `setup_step` is the wizard's next
    # step, or "" once the owner has been through it; `setup_done` lists the steps they
    # completed (not skipped), for the "Finish setting up" checklist on Home.
    setup_step = models.CharField(max_length=20, blank=True, default="details")
    setup_done = ArrayField(models.CharField(max_length=20), default=list, blank=True)
    setup_hidden = models.BooleanField(default=False)  # the owner dismissed the checklist
    # Stock rules (Settings). Off by default: stock out can't take more than is there.
    allow_negative_stock = models.BooleanField(_("allow stock below zero"), default=False)
    # Purchase order rules (Settings, brief 8.9). The approval limit is blank when no
    # order needs approval; at or above it, an order from someone who can't approve
    # waits for someone who can.
    po_prefix = models.CharField(
        _("purchase order prefix"), max_length=10, default="PO", validators=[DOC_PREFIX]
    )
    grn_prefix = models.CharField(
        _("goods receipt prefix"), max_length=10, default="GRN", validators=[DOC_PREFIX]
    )
    po_approval_limit = models.DecimalField(
        _("approval needed from"), max_digits=14, decimal_places=2, null=True, blank=True
    )
    allow_over_receiving = models.BooleanField(
        _("allow receiving more than ordered"), default=False
    )
    round_off_totals = models.BooleanField(_("round totals to the rupee"), default=True)
    po_terms = models.TextField(_("terms on every purchase order"), max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        verbose_name = _("business")
        verbose_name_plural = _("businesses")
        constraints = [
            models.CheckConstraint(
                condition=Q(gst_registered=False) | ~Q(gstin=""),
                name="business_gstin_when_registered",
                violation_error_message=_("Enter the GSTIN, or choose No"),
            ),
            models.CheckConstraint(
                condition=Q(financial_year_start_month__gte=1, financial_year_start_month__lte=12),
                name="business_fy_start_month_valid",
            ),
            models.CheckConstraint(
                condition=Q(po_approval_limit__isnull=True) | Q(po_approval_limit__gte=0),
                name="business_po_approval_limit_not_negative",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_active(self) -> bool:
        return self.status == self.Status.ACTIVE

    def clean(self) -> None:
        if self.gst_registered:
            if not self.gstin:
                raise ValidationError({"gstin": _("Enter the GSTIN, or choose No")})
            try:
                self.gstin = validate_gstin(self.gstin, state_code=self.state or None)
            except ValidationError as error:  # show it next to the GSTIN box
                raise ValidationError({"gstin": error.error_list}) from error
        else:
            self.gstin = ""


class Role(TenantModel):
    """A set of permission codes. Four system roles per business, plus custom ones."""

    system_key = models.CharField(
        max_length=20, choices=permissions.SystemRole.CHOICES, blank=True, editable=False
    )
    name = models.CharField(_("role name"), max_length=60, blank=True)
    permissions = ArrayField(models.CharField(max_length=50), default=list, blank=True)
    is_archived = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "system_key"],
                condition=~Q(system_key=""),
                name="role_one_system_role_each",
            ),
            models.UniqueConstraint(
                "business",
                Lower("name"),
                condition=Q(system_key=""),
                name="role_custom_name_unique",
                violation_error_message=_("A role with this name already exists."),
            ),
            models.CheckConstraint(
                condition=~Q(system_key="") | ~Q(name=""),
                name="role_custom_has_name",
            ),
        ]

    def __str__(self) -> str:
        return str(self.label)

    @property
    def label(self) -> str:
        if self.system_key:
            return permissions.SystemRole.LABELS[self.system_key]
        return self.name

    @property
    def is_owner(self) -> bool:
        return self.system_key == permissions.SystemRole.OWNER

    def clean(self) -> None:
        unknown = permissions.unknown_codes(self.permissions)
        if unknown:
            raise ValidationError({"permissions": f"Unknown permission codes: {sorted(unknown)}"})
        if not self.is_owner and set(self.permissions) & permissions.OWNER_ONLY:
            raise ValidationError({"permissions": _("Only the Owner role can manage the team.")})

    def has_perm(self, code: str) -> bool:
        if self.is_owner:
            return code in permissions.ALL_CODES
        return code in self.permissions and code not in permissions.OWNER_ONLY


class AuditEvent(TenantModel):
    """One thing someone did in a business: "Asha changed Ravi's role to Manager".

    Written only by apps/businesses/audit.py:record(), called from services. Never
    changed or deleted (save() and delete() refuse). `created_by` is who did it.
    """

    action = models.CharField(max_length=40)  # a key of audit.ACTIONS
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.UUIDField(null=True, blank=True)  # the target's public_id
    # The target's name when it happened, so the log still reads well if it's renamed.
    target_label = models.CharField(max_length=200, blank=True)
    changes = models.JSONField(default=dict, blank=True)  # {"field": [before, after]}
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["business", "-created_at"], name="audit_business_time"),
            models.Index(fields=["business", "action"], name="audit_business_action"),
        ]

    def __str__(self) -> str:
        return f"{self.action} {self.target_label}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Audit events are never changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit events are never deleted.")


class Membership(TenantModel):
    """This person belongs to this business, with this role."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="memberships"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="memberships")
    is_active = models.BooleanField(default=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    joined_at = models.DateTimeField(default=timezone.now)
    # Updated by the tenant middleware at most every few minutes (Team page: "last active").
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "user"], name="membership_once_per_business"
            ),
        ]
        indexes = [
            models.Index(fields=["business", "is_active"], name="membership_business_active")
        ]

    def __str__(self) -> str:
        return f"{self.user} in {self.business_id} as {self.role_id}"

    def has_perm(self, code: str) -> bool:
        return self.is_active and self.role.has_perm(code)

    @property
    def is_owner(self) -> bool:
        return self.role.is_owner


class SubmittedForm(TenantModel):
    """A form that has been saved once, by its hidden one-time key (D-011).

    Phones on slow networks double-submit: the person taps Save, nothing seems to
    happen, they tap again. Each form carries a random key; the service saves the key
    in the same transaction as the work. A second request with the same key hits the
    unique constraint and is recognised as a repeat, so stock is never added twice.
    See apps/businesses/idempotency.py.
    """

    key = models.UUIDField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["business", "key"], name="submittedform_key_once")
        ]


class DocumentSequence(TenantModel):
    """The next number for one kind of document in one business (brief 6.5).

    Item codes (ITEM-0001) now; PO/2026-27/0001 and GRN numbers from Phase 4, with
    `financial_year` set. apps/businesses/numbering.py locks the row while taking a
    number, so two people saving at the same moment never get the same one.
    """

    doc_type = models.CharField(max_length=20)
    financial_year = models.CharField(max_length=7, blank=True)  # "2026-27", or "" for none
    next_number = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "doc_type", "financial_year"], name="docsequence_one_per_kind"
            )
        ]


class Invite(TenantModel):
    """A one-time link that lets one person join a business with a role (D-009).

    The link holds a random token. Only its SHA-256 hash is stored, so a copy of the
    database can't be turned into working links. The link works once, for 7 days, and
    only for the mobile number it was made for.
    """

    class Status(models.TextChoices):
        PENDING = "pending", _("Waiting")
        ACCEPTED = "accepted", _("Joined")
        REVOKED = "revoked", _("Cancelled")
        EXPIRED = "expired", _("Expired")

    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="invites")
    name = models.CharField(_("name"), max_length=150)
    phone = PhoneNumberField(_("mobile number"))
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["business", "-created_at"], name="invite_business_time")]

    def __str__(self) -> str:
        return self.name

    @property
    def status(self) -> str:
        if self.accepted_at:
            return self.Status.ACCEPTED
        if self.revoked_at:
            return self.Status.REVOKED
        if self.expires_at <= timezone.now():
            return self.Status.EXPIRED
        return self.Status.PENDING

    @property
    def status_label(self) -> str:
        return self.Status(self.status).label

    @property
    def is_usable(self) -> bool:
        return self.status == self.Status.PENDING
