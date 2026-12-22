"""The items list: search, filters, sorting and stock figures (brief 8.3).

Everything is one database query for the page of items, plus one to count them for the
page links (and one for the total value, when it's shown). The stock figures come from
subqueries on StockLevel, so 50 rows never mean 50 extra queries (brief 15: no N+1).

Words used here:
- in_stock: the item's quantity across every location. "Low" and "Out of stock" use
  this, because the reorder level is for the whole business (D-044).
- shown: the quantity in the In stock column. The same as in_stock, unless a location
  is chosen in the filters; then it's the quantity at that location.
"""

from dataclasses import dataclass
from decimal import Decimal

from django.contrib.postgres.search import TrigramWordSimilarity
from django.db.models import (
    DecimalField,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
)
from django.db.models.functions import Coalesce, Collate

from apps.core.search import normalize

from .models import Item, Location, StockLevel

# Sort names the way each language's speakers expect (ICU collations, D-014).
COLLATIONS = {"gu": "gu-x-icu", "hi": "hi-x-icu"}
DEFAULT_COLLATION = "en-x-icu"

QUANTITY = DecimalField(max_digits=14, decimal_places=3)
VALUE = DecimalField(max_digits=28, decimal_places=5)

# D-044: out of stock at 0 or below; low at or below a reorder level that is set.
OUT = Q(in_stock__lte=0)
LOW_OR_OUT = OUT | Q(reorder_level__gt=0, in_stock__lte=F("reorder_level"))


def _stock(business, location: Location | None = None):
    levels = StockLevel.objects.for_business(business).filter(item=OuterRef("pk"))
    if location is not None:
        levels = levels.filter(location=location)
    total = levels.values("item").annotate(total=Sum("quantity")).values("total")[:1]
    return Coalesce(Subquery(total), Decimal(0), output_field=QUANTITY)


@dataclass
class Filters:
    """What the filter form asked for. Every field is optional."""

    search: str = ""
    category: object = None  # a Category
    stock: str = ""  # "", "low" (low or out of stock) or "out"
    location: Location | None = None
    archived: bool = False
    sort: str = ""  # "", "name", "code", "stock", "value", "newest"


def items(business, filters: Filters, *, language: str = "en") -> QuerySet[Item]:
    """The items matching `filters`, with `in_stock`, `shown` and `value` on each."""
    found = (
        Item.objects.for_business(business)
        .filter(is_archived=filters.archived)
        .select_related("unit", "category__parent")
        .annotate(in_stock=_stock(business))
    )
    if filters.location is not None:
        found = found.annotate(shown=_stock(business, filters.location))
    else:
        found = found.annotate(shown=F("in_stock"))
    found = found.annotate(
        value=ExpressionWrapper(F("shown") * F("average_cost"), output_field=VALUE)
    )

    words = normalize(filters.search).split()
    for word in words:
        # search_text is already normalised (lower case, no virama...), so a plain
        # "contains" is right, and the trigram index makes it fast.
        found = found.filter(search_text__contains=word)
    if filters.category is not None:
        found = found.filter(Q(category=filters.category) | Q(category__parent=filters.category))
    if filters.stock == "low":
        found = found.filter(LOW_OR_OUT)
    elif filters.stock == "out":
        found = found.filter(OUT)

    name = Collate("name", COLLATIONS.get(language, DEFAULT_COLLATION))
    if filters.sort == "code":
        return found.order_by(Collate("code", DEFAULT_COLLATION), "pk")
    if filters.sort == "stock":
        return found.order_by("shown", name, "pk")
    if filters.sort == "value":
        return found.order_by(F("value").desc(), name, "pk")
    if filters.sort == "newest":
        return found.order_by("-created_at", "-pk")
    if words and not filters.sort:
        # Best match first: "cement" before "white cement putty".
        rank = TrigramWordSimilarity(" ".join(words), "search_text")
        return found.annotate(rank=rank).order_by("-rank", name, "pk")
    return found.order_by(name, "pk")


def total_value(found: QuerySet[Item]) -> Decimal:
    """What the listed stock is worth at average cost, for the list's last row."""
    total = found.order_by().aggregate(total=Sum("value"))["total"]
    return total or Decimal(0)


def status(item: Item) -> str:
    """ "out", "low" or "" for one listed item (it needs the in_stock annotation)."""
    if item.in_stock <= 0:
        return "out"
    if item.reorder_level > 0 and item.in_stock <= item.reorder_level:
        return "low"
    return ""


def low_stock_count(business) -> int:
    """How many items in use are low or out of stock (D-044), for Home."""
    return (
        Item.objects.for_business(business)
        .filter(is_archived=False)
        .annotate(in_stock=_stock(business))
        .filter(LOW_OR_OUT)
        .count()
    )
