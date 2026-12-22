"""Purchase orders and their lines (brief 7 and 8.5).

    PurchaseOrder ──< PurchaseOrderLine >── Item
         │
         ├──< PurchaseOrderRevision   (what was sent before each change)
         └──< ShareLink               (opens the PDF without signing in, for 30 days)

An order's life (apps/purchasing/orders.py moves it, one function per step):

    Draft ──> Waiting for approval ──> Approved ──> Sent ──> Partly received ──> Received
      │        (total at or above the    │            │            │
      │         limit, and the person     │            └──> Closed short (with a reason)
      │         can't approve)            │
      └──────────── Sent (no approval needed) ──> ... Cancelled (only if nothing received)

Money is stored as worked out by apps/gst/tax.py when the order was last saved: the
lines' taxable value and taxes, and the order's totals. A sent order keeps a copy of the
business's, supplier's and delivery details (`snapshot`), so its PDF doesn't change when
someone edits the supplier later.
"""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import Language
from apps.businesses.tenancy import TenantModel
from apps.gst.tax import TaxMode

MONEY = {"max_digits": 14, "decimal_places": 2}
QUANTITY = {"max_digits": 14, "decimal_places": 3}


class OrderStatus(models.TextChoices):
    DRAFT = "draft", _("Draft")
    PENDING_APPROVAL = "pending_approval", _("Waiting for approval")
    APPROVED = "approved", _("Approved, not sent")
    SENT = "sent", _("Sent")
    PARTLY_RECEIVED = "partly_received", _("Partly received")
    RECEIVED = "received", _("Received")
    CLOSED = "closed", _("Closed short")
    CANCELLED = "cancelled", _("Cancelled")


# Orders whose lines can be changed only as a new revision (the supplier has seen them).
SENT_STATUSES = (OrderStatus.SENT, OrderStatus.PARTLY_RECEIVED)
# Orders still waiting for goods.
OPEN_STATUSES = (OrderStatus.APPROVED, OrderStatus.SENT, OrderStatus.PARTLY_RECEIVED)
FINISHED_STATUSES = (OrderStatus.RECEIVED, OrderStatus.CLOSED, OrderStatus.CANCELLED)


class PurchaseOrder(TenantModel):
    number = models.CharField(_("order number"), max_length=40, blank=True, editable=False)
    supplier = models.ForeignKey(
        "suppliers.Supplier",
        on_delete=models.PROTECT,
        related_name="orders",
        verbose_name=_("supplier"),
    )
    deliver_to = models.ForeignKey(
        "inventory.Location",
        on_delete=models.PROTECT,
        related_name="orders",
        verbose_name=_("deliver to"),
    )
    order_date = models.DateField(_("order date"))
    expected_date = models.DateField(_("expected by"), null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=OrderStatus.choices, default=OrderStatus.DRAFT, editable=False
    )
    revision = models.PositiveSmallIntegerField(default=0, editable=False)
    language = models.CharField(
        _("language of the order"), max_length=5, choices=Language.choices, default="en"
    )
    tax_mode = models.CharField(
        max_length=12, choices=TaxMode.choices, default=TaxMode.NONE, editable=False
    )
    taxable = models.DecimalField(**MONEY, default=0, editable=False)
    discount = models.DecimalField(**MONEY, default=0, editable=False)
    cgst = models.DecimalField(**MONEY, default=0, editable=False)
    sgst = models.DecimalField(**MONEY, default=0, editable=False)  # SGST or UTGST
    igst = models.DecimalField(**MONEY, default=0, editable=False)
    round_off = models.DecimalField(**MONEY, default=0, editable=False)
    grand_total = models.DecimalField(**MONEY, default=0, editable=False)
    notes = models.TextField(_("note for the supplier"), blank=True)
    terms = models.TextField(_("terms"), blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        editable=False,
    )
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)
    sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    finished_at = models.DateTimeField(null=True, blank=True, editable=False)
    # Why it was sent back, cancelled or closed short.
    status_reason = models.TextField(blank=True, editable=False)
    snapshot = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "number"],
                condition=~Q(number=""),
                name="order_number_unique",
            ),
            models.CheckConstraint(
                condition=Q(status="draft") | ~Q(number=""),
                name="order_numbered_once_placed",
            ),
            models.CheckConstraint(
                condition=Q(taxable__gte=0, grand_total__gte=0), name="order_totals_not_negative"
            ),
        ]
        indexes = [
            models.Index(fields=["business", "status", "-order_date"], name="order_business_list"),
            models.Index(fields=["business", "supplier"], name="order_business_supplier"),
        ]

    def __str__(self) -> str:
        return self.number or str(_("Draft order"))

    @property
    def tax(self):
        return self.cgst + self.sgst + self.igst

    @property
    def is_finished(self) -> bool:
        return self.status in FINISHED_STATUSES


class PurchaseOrderLine(TenantModel):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    item = models.ForeignKey("inventory.Item", on_delete=models.PROTECT, related_name="order_lines")
    # The item's name and HSN code when the line was written, as printed on the PDF.
    description = models.CharField(max_length=200)
    hsn_code = models.CharField(max_length=8, blank=True)
    unit = models.ForeignKey("inventory.Unit", on_delete=models.PROTECT, related_name="+")
    quantity = models.DecimalField(**QUANTITY, validators=[MinValueValidator(0)])
    rate = models.DecimalField(**MONEY, validators=[MinValueValidator(0)])
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gross = models.DecimalField(**MONEY, default=0)
    discount = models.DecimalField(**MONEY, default=0)
    taxable = models.DecimalField(**MONEY, default=0)
    cgst = models.DecimalField(**MONEY, default=0)
    sgst = models.DecimalField(**MONEY, default=0)
    igst = models.DecimalField(**MONEY, default=0)
    total = models.DecimalField(**MONEY, default=0)
    # Kept by the receiving service (step 7), in the same transaction as the stock.
    received = models.DecimalField(**QUANTITY, default=0, editable=False)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0, rate__gte=0, received__gte=0),
                name="orderline_numbers_valid",
            ),
            models.CheckConstraint(
                condition=Q(discount_percent__gte=0, discount_percent__lte=100),
                name="orderline_discount_0_to_100",
            ),
        ]

    def __str__(self) -> str:
        return self.description

    @property
    def tax(self):
        return self.cgst + self.sgst + self.igst

    @property
    def pending(self):
        """Still to come: ordered minus received, never below 0."""
        return max(self.quantity - self.received, 0)


class PurchaseOrderRevision(TenantModel):
    """What the supplier had before a change: the order as sent, kept as JSON."""

    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="revisions")
    revision = models.PositiveSmallIntegerField()
    reason = models.TextField(blank=True)
    snapshot = models.JSONField()

    class Meta:
        ordering = ["revision"]
        constraints = [
            models.UniqueConstraint(fields=["order", "revision"], name="revision_once_per_order")
        ]


class ShareLink(TenantModel):
    """Lets anyone who has the link open this order's PDF, until it expires or is turned
    off (apps/purchasing/sharing.py). The link itself isn't stored: it is worked out from
    `public_id` and our SECRET_KEY."""

    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="share_links")
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["order"], condition=Q(revoked_at=None), name="one_share_link_per_order"
            )
        ]

    def __str__(self) -> str:
        return f"{self.order_id} ({self.expires_at:%Y-%m-%d})"
