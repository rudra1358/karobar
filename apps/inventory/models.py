"""Items and stock (brief Sections 7 and 8.3).

    Unit ─┐        ┌─ Category
          Item ────┤
                   └─< StockLevel >── Location      (how much is where, right now)
                   └─< StockMovement >── Location   (every change, forever)

The two stock tables work together:
- **StockMovement** is the ledger: one row for every change ("+10 pcs, stock in",
  "-2 pcs, damaged"). Rows are never changed or deleted (D-040); a mistake is fixed
  with a new movement that reverses it.
- **StockLevel** is the running balance per item and location, so pages don't add up
  thousands of movements. It is a cache of the ledger: the stock service updates it in
  the same transaction as each movement, and `manage.py check_stock` proves the two
  agree.

Nothing here changes stock. Only apps/inventory/services.py does.
"""

from django.contrib.postgres.indexes import GinIndex
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from apps.businesses.tenancy import TenantModel
from apps.core.search import normalize
from apps.gst.states import state_choices

from . import units

MONEY = {"max_digits": 14, "decimal_places": 2}  # CLAUDE.md: money is Decimal(14,2)
QUANTITY = {"max_digits": 14, "decimal_places": 3}  # quantities allow grams and ml


class Location(TenantModel):
    """Where stock is kept: the shop, a godown. Every business has a default one
    ("Main"). Location choices stay hidden until a business has two (brief Section 7)."""

    name = models.CharField(_("name"), max_length=80)
    address = models.TextField(_("address"), blank=True)
    # Blank means the business's own state. It decides CGST + SGST or IGST on orders
    # delivered here (apps/gst/tax.py).
    state = models.CharField(_("state"), max_length=2, choices=state_choices, blank=True)
    is_default = models.BooleanField(default=False, editable=False)
    is_archived = models.BooleanField(default=False, editable=False)

    class Meta:
        ordering = ["-is_default", "name"]
        constraints = [
            models.UniqueConstraint(
                "business",
                Lower("name"),
                name="location_name_unique",
                violation_error_message=_("A location with this name already exists."),
            ),
            models.UniqueConstraint(
                fields=["business"], condition=Q(is_default=True), name="location_one_default"
            ),
            models.CheckConstraint(
                condition=~Q(is_default=True, is_archived=True),
                name="location_default_not_archived",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def delivery_state(self) -> str:
        """The state goods delivered here arrive in: its own, or the business's."""
        return self.state or self.business.state


class Unit(TenantModel):
    """How an item is counted: pieces, kg, box. Seeded ones have a `system_key` and a
    translated name (apps/inventory/units.py); owners can add their own."""

    system_key = models.CharField(max_length=20, choices=units.CHOICES, blank=True, editable=False)
    name = models.CharField(_("unit name"), max_length=40, blank=True)
    symbol = models.CharField(
        _("short name"),
        max_length=12,
        blank=True,
        help_text=_("Shown after quantities, like “10 tin”. Leave empty to use the name."),
    )
    allows_decimal = models.BooleanField(
        _("allow part quantities"),
        default=False,
        help_text=_("Yes for things weighed or measured, like 2.5 kg. No for things counted."),
    )
    is_archived = models.BooleanField(default=False, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["business", "system_key"],
                condition=~Q(system_key=""),
                name="unit_one_system_unit_each",
            ),
            models.UniqueConstraint(
                "business",
                Lower("name"),
                condition=Q(system_key=""),
                name="unit_custom_name_unique",
                violation_error_message=_("A unit with this name already exists."),
            ),
            models.CheckConstraint(
                condition=~Q(system_key="") | ~Q(name=""), name="unit_custom_has_name"
            ),
        ]

    def __str__(self) -> str:
        return str(self.label)

    @property
    def label(self) -> str:
        if self.system_key:
            return str(units.BY_KEY[self.system_key].name)
        return self.name

    @property
    def short(self) -> str:
        """What follows a quantity: "pcs", "kg", or the owner's own short name."""
        if self.system_key:
            return str(units.BY_KEY[self.system_key].symbol)
        return self.symbol or self.name


class Category(TenantModel):
    """A group of items ("Pipes", "Cement"). One level deep (D-041): a category may have
    a parent, but a parent can't have one."""

    name = models.CharField(_("category name"), max_length=60)
    parent = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
        verbose_name=_("inside"),
    )
    is_archived = models.BooleanField(default=False, editable=False)

    class Meta:
        verbose_name_plural = _("categories")
        constraints = [
            models.UniqueConstraint(
                "business",
                Lower("name"),
                name="category_name_unique",
                violation_error_message=_("A category with this name already exists."),
            ),
            models.CheckConstraint(
                condition=~Q(parent=models.F("id")), name="category_not_own_parent"
            ),
        ]

    def __str__(self) -> str:
        if self.parent_id:
            return f"{self.parent.name} / {self.name}"
        return self.name


class Item(TenantModel):
    """Something the business buys and keeps in stock."""

    name = models.CharField(_("item name"), max_length=120)
    local_name = models.CharField(
        _("name in Gujarati or Hindi"),
        max_length=120,
        blank=True,
        help_text=_("Optional. Search finds the item by either name."),
    )
    code = models.CharField(
        _("item code"),
        max_length=30,
        help_text=_("Leave empty and we'll make one, like ITEM-0012."),
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="items",
        verbose_name=_("category"),
    )
    unit = models.ForeignKey(
        Unit, on_delete=models.PROTECT, related_name="items", verbose_name=_("unit")
    )
    hsn_code = models.CharField(_("HSN code"), max_length=8, blank=True)
    gst_rate = models.ForeignKey(
        "gst.GstRate",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name=_("GST rate"),
    )
    purchase_price = models.DecimalField(
        _("usual purchase price"),
        **MONEY,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text=_("Per unit, before GST. Used to fill in new purchase orders."),
    )
    # Kept by the stock service (D-039); never typed in.
    average_cost = models.DecimalField(**MONEY, default=0, editable=False)
    reorder_level = models.DecimalField(
        _("reorder level"),
        **QUANTITY,
        default=0,
        validators=[MinValueValidator(0)],
        help_text=_("When stock falls to this or below, the item shows as low. 0 means never."),
    )
    reorder_quantity = models.DecimalField(
        _("usual order quantity"),
        **QUANTITY,
        default=0,
        validators=[MinValueValidator(0)],
        help_text=_("How much you usually order when it runs low."),
    )
    # Reordering from low stock groups items into one draft order per usual supplier.
    preferred_supplier = models.ForeignKey(
        "suppliers.Supplier",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="usual_items",
        verbose_name=_("usual supplier"),
    )
    notes = models.TextField(_("notes"), blank=True)
    is_archived = models.BooleanField(default=False, editable=False)
    # Name, local name and code, normalised for search (apps/core/search.py, D-014).
    search_text = models.TextField(editable=False, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                "business",
                Lower("code"),
                name="item_code_unique",
                violation_error_message=_("Another item already has this code."),
            ),
            models.UniqueConstraint(
                "business",
                Lower("name"),
                name="item_name_unique",
                violation_error_message=_("An item with this name already exists."),
            ),
            models.CheckConstraint(
                condition=Q(purchase_price__gte=0) | Q(purchase_price__isnull=True),
                name="item_purchase_price_not_negative",
            ),
            models.CheckConstraint(condition=Q(average_cost__gte=0), name="item_cost_not_negative"),
            models.CheckConstraint(
                condition=Q(reorder_level__gte=0, reorder_quantity__gte=0),
                name="item_reorder_not_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["business", "is_archived", "name"], name="item_business_list"),
            models.Index(fields=["business", "category"], name="item_business_category"),
            # Trigram index: makes "contains" search on search_text fast (pg_trgm, D-014).
            GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"], name="item_search_trgm"),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        self.search_text = normalize(self.name, self.local_name, self.code)
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and {"name", "local_name", "code"} & set(update_fields):
            kwargs["update_fields"] = {*update_fields, "search_text"}
        super().save(*args, **kwargs)


class StockLevel(TenantModel):
    """How much of one item is at one location right now. Changed only by the stock
    service, in the same transaction as the movement that explains the change."""

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="levels")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="levels")
    quantity = models.DecimalField(**QUANTITY, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["item", "location"], name="stocklevel_one_per_place")
        ]
        indexes = [models.Index(fields=["business", "item"], name="stocklevel_business_item")]

    def __str__(self) -> str:
        return f"{self.item_id}@{self.location_id}: {self.quantity}"


class MovementKind(models.TextChoices):
    """Why stock changed (brief Section 7). Plus STOCK_OUT_OTHER for "Other" on the
    Stock out form, which the brief's list didn't have a type for."""

    OPENING = "opening", _("Opening stock")
    PURCHASE_RECEIPT = "purchase_receipt", _("Goods received")
    STOCK_IN_OTHER = "stock_in_other", _("Stock in")
    STOCK_OUT_USED = "stock_out_used", _("Used")
    STOCK_OUT_SOLD = "stock_out_sold", _("Sold")
    DAMAGE_WASTAGE = "damage_wastage", _("Damaged or wasted")
    RETURN_TO_SUPPLIER = "return_to_supplier", _("Returned to supplier")
    STOCK_OUT_OTHER = "stock_out_other", _("Stock out (other)")
    COUNT_CORRECTION = "count_correction", _("Count corrected")
    TRANSFER_IN = "transfer_in", _("Moved in")
    TRANSFER_OUT = "transfer_out", _("Moved out")
    REVERSAL = "reversal", _("Undone")


class StockMovement(TenantModel):
    """One change to stock. Never changed or deleted (D-040): save() and delete() refuse,
    and a database trigger (migration 0002) blocks UPDATE and DELETE for every role."""

    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="movements")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=20, choices=MovementKind.choices)
    quantity = models.DecimalField(**QUANTITY)  # positive: in; negative: out
    # Per unit. For stock in, what it cost; for stock out, the average cost at the time.
    unit_cost = models.DecimalField(**MONEY, null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    # The quantity at this location just after this movement.
    balance_after = models.DecimalField(**QUANTITY)
    # Movements saved by one action (a transfer's two rows) share a posting ID.
    posting = models.UUIDField(db_index=True)
    # The movement this one undoes. One-to-one: a movement can be undone only once.
    reverses = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversed_by"
    )
    # What caused it, when that's a document: "goods_receipt" and the receipt's
    # public ID (apps/purchasing/receiving.py).
    reference_type = models.CharField(max_length=30, blank=True)
    reference_id = models.UUIDField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(condition=~Q(quantity=0), name="movement_not_zero"),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0) | Q(unit_cost__isnull=True),
                name="movement_cost_not_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["business", "item", "-id"], name="movement_item_time"),
            models.Index(fields=["business", "location", "-id"], name="movement_location_time"),
            models.Index(fields=["business", "kind", "-id"], name="movement_kind_time"),
        ]

    def __str__(self) -> str:
        return f"{self.kind} {self.quantity} of {self.item_id}"

    @property
    def is_in(self) -> bool:
        return self.quantity > 0

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Stock movements are never changed (D-040). Record a reversal.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Stock movements are never deleted (D-040). Record a reversal.")


class ImportJob(TenantModel):
    """One upload of items, opening stock or suppliers, between "preview" and "confirm"
    (D-042).

    The file itself isn't kept: `data` holds the column headers and, per row, what was
    in it, the checked values and any problems. Confirming adds the good rows once
    (the job row is locked, and only a job in preview can be confirmed)."""

    class Kind(models.TextChoices):
        ITEMS = "items", _("Items")
        OPENING_STOCK = "opening_stock", _("Opening stock")
        SUPPLIERS = "suppliers", _("Suppliers")

    class Status(models.TextChoices):
        PREVIEW = "preview", _("Waiting for you to check")
        DONE = "done", _("Added")
        CANCELLED = "cancelled", _("Cancelled")

    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PREVIEW)
    file_name = models.CharField(max_length=200)
    data = models.JSONField(default=dict)
    good_count = models.PositiveIntegerField(default=0)
    bad_count = models.PositiveIntegerField(default=0)
    added_count = models.PositiveIntegerField(default=0)  # after confirming
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["business", "-created_at"], name="importjob_business_time")]

    def __str__(self) -> str:
        return self.file_name
