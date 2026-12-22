"""Pages for items: the list, add, change, archive and restore, and the item's page.

Who sees what (D-038):
- items.view: the list and the item's page.
- stock.view: quantities, Low / Out of stock, and the stock filters.
- prices.purchase.view (with stock.view): purchase price, average cost, stock value.
- items.manage: add, change, archive, restore.
"""

from zoneinfo import ZoneInfo

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.businesses.decorators import permission_required
from apps.businesses.idempotency import AlreadySaved

from . import export, items
from . import item_list as listing
from .catalogue_views import _save_or_errors
from .forms import ItemFilterForm, ItemForm, NewItemForm
from .models import Item, Location, StockLevel
from .stock_views import can_undo, ledger_context, movements_for

ITEMS_PER_PAGE = 50
RECENT = 10  # entries on the item's page; the rest are on its history page


def _can(request, code: str) -> bool:
    return request.membership.has_perm(code)


def _visibility(request) -> dict:
    show_stock = _can(request, "stock.view")
    return {
        "can_manage": _can(request, "items.manage"),
        "show_stock": show_stock,
        "show_price": _can(request, "prices.purchase.view"),
        "show_value": show_stock and _can(request, "prices.purchase.view"),
        "show_suppliers": _can(request, "suppliers.view"),
    }


def _item(request, public_id) -> Item:
    found = Item.objects.for_business(request.business).select_related(
        "unit", "category__parent", "gst_rate", "preferred_supplier"
    )
    return get_object_or_404(found, public_id=public_id)


# --- The list ---------------------------------------------------------------------------


@permission_required("items.view")
def item_list(request: HttpRequest) -> HttpResponse:
    business = request.business
    seen = _visibility(request)
    form = ItemFilterForm(
        request.GET or None,
        business=business,
        show_stock=seen["show_stock"],
        show_value=seen["show_value"],
    )
    filters = form.filters()
    found = listing.items(business, filters, language=get_language() or "en")
    page = Paginator(found, ITEMS_PER_PAGE).get_page(request.GET.get("page"))
    rows = [(item, listing.status(item)) for item in page]
    query = request.GET.copy()
    query.pop("page", None)
    has_items = bool(rows) or Item.objects.for_business(business).exists()
    return render(
        request,
        "inventory/item_list.html",
        {
            **seen,
            "form": form,
            "filters": filters,
            "page": page,
            "rows": rows,
            "chips": _chips(form, filters, query),
            # Keep "Filter and sort" open while any of its filters is in use.
            "filters_open": bool(
                filters.category or filters.stock or filters.location or filters.sort
            )
            or filters.archived,
            "query": query.urlencode(),
            "has_items": has_items,
            "can_reorder": bool(filters.stock) and _can(request, "purchasing.po.manage"),
            "total_value": listing.total_value(found) if seen["show_value"] and rows else None,
        },
    )


def _chips(form, filters, query) -> list[tuple[str, str]]:
    """One removable chip per filter in use: (text, link without that filter)."""
    shown = []
    for name, text in (
        ("q", f"“{filters.search}”" if filters.search else ""),
        ("category", str(filters.category) if filters.category else ""),
        ("stock", dict(ItemFilterForm.STOCK_CHOICES).get(filters.stock) if filters.stock else ""),
        ("location", str(filters.location) if filters.location else ""),
        ("show", _("Archived items") if filters.archived else ""),
    ):
        if text and name in form.fields:
            without = query.copy()
            without.pop(name, None)
            shown.append((text, without.urlencode()))
    return shown


# --- Add and change ---------------------------------------------------------------------


@permission_required("items.manage")
def item_create(request: HttpRequest) -> HttpResponse:
    seen = _visibility(request)
    form = NewItemForm(
        request.POST or None,
        business=request.business,
        show_price=seen["show_price"],
        show_stock=_can(request, "stock.adjust"),
        show_suppliers=seen["show_suppliers"],
    )
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        key = data.pop("form_key")
        try:
            item = _save_or_errors(
                form,
                lambda: items.create_item(
                    business=request.business, by=request.user, key=key, **data
                ),
            )
        except AlreadySaved:
            messages.info(request, _("This item was already added."))
            return redirect("inventory:item_list")
        if item:
            messages.success(request, _("%(name)s is added.") % {"name": item.name})
            if "add_another" in request.POST:
                return redirect("inventory:item_create")
            return redirect("inventory:item_detail", public_id=item.public_id)
    return render(request, "inventory/item_form.html", {**seen, "form": form, "item": None})


@permission_required("items.manage")
def item_edit(request: HttpRequest, public_id) -> HttpResponse:
    item = _item(request, public_id)
    seen = _visibility(request)
    initial = {
        "name": item.name,
        "local_name": item.local_name,
        "unit": item.unit,
        "category": item.category,
        "code": item.code,
        "purchase_price": item.purchase_price,
        "reorder_level": item.reorder_level or None,
        "reorder_quantity": item.reorder_quantity or None,
        "hsn_code": item.hsn_code,
        "gst_rate": item.gst_rate,
        "preferred_supplier": item.preferred_supplier,
        "notes": item.notes,
    }
    form = ItemForm(
        request.POST or None,
        initial=initial,
        business=request.business,
        item=item,
        show_price=seen["show_price"],
        show_suppliers=seen["show_suppliers"],
    )
    if request.method == "POST" and form.is_valid():
        saved = _save_or_errors(
            form, lambda: items.update_item(item=item, by=request.user, **form.cleaned_data)
        )
        if saved:
            messages.success(request, _("%(name)s is saved.") % {"name": saved.name})
            return redirect("inventory:item_detail", public_id=saved.public_id)
        item.refresh_from_db()  # the failed save may have changed it in memory
    return render(request, "inventory/item_form.html", {**seen, "form": form, "item": item})


@require_POST
@permission_required("items.manage")
def item_archive(request: HttpRequest, public_id) -> HttpResponse:
    item = _item(request, public_id)
    items.archive_item(item=item, by=request.user)
    messages.success(
        request,
        _("%(name)s is archived. Its history is kept, and you can restore it.")
        % {"name": item.name},
    )
    return redirect("inventory:item_list")


@require_POST
@permission_required("items.manage")
def item_restore(request: HttpRequest, public_id) -> HttpResponse:
    item = _item(request, public_id)
    items.restore_item(item=item, by=request.user)
    messages.success(request, _("%(name)s is back in the items list.") % {"name": item.name})
    return redirect("inventory:item_detail", public_id=item.public_id)


# --- The item's page --------------------------------------------------------------------


@permission_required("items.view")
def item_detail(request: HttpRequest, public_id) -> HttpResponse:
    """The item's stock per location, the buttons that change it, its latest stock
    entries, and its details."""
    item = _item(request, public_id)
    seen = _visibility(request)
    levels = []
    total = None
    recent = []
    if seen["show_stock"]:
        business = request.business
        locations = Location.objects.for_business(business).order_by("-is_default", "name")
        quantities = dict(
            StockLevel.objects.for_business(business)
            .filter(item=item)
            .values_list("location_id", "quantity")
        )
        # Every active location, plus an archived one only if it still has this item.
        levels = [
            (location, quantities.get(location.pk, 0))
            for location in locations
            if not location.is_archived or quantities.get(location.pk)
        ]
        total = sum((quantity for _location, quantity in levels), start=0)
        item.in_stock = total
        recent = [(m, can_undo(m)) for m in movements_for(business, item)[: RECENT + 1]]
    return render(
        request,
        "inventory/item_detail.html",
        {
            **seen,
            "item": item,
            "levels": levels,
            "total": total,
            "status": listing.status(item) if total is not None else "",
            "value": total * item.average_cost if seen["show_value"] else None,
            "recent": recent[:RECENT],
            "more_history": len(recent) > RECENT,
            "can_adjust": _can(request, "stock.adjust") and not item.is_archived,
            "can_order": _can(request, "purchasing.po.manage") and not item.is_archived,
            "coming": _coming(request, item),
            "can_count": _can(request, "stock.count") and not item.is_archived,
            **ledger_context(request),
        },
    )


def _coming(request, item) -> list:
    """Orders that will bring more of this item, for people who may see orders."""
    if not _can(request, "purchasing.po.view"):
        return []
    from apps.purchasing.reorder import pending_lines  # that app imports this one

    lines = pending_lines(request.business).filter(item=item)
    return list(lines.select_related("order__supplier", "unit").order_by("-order__pk"))


# --- Download ---------------------------------------------------------------------------

EXPORTS = {
    "csv": ("text/csv; charset=utf-8", export.to_csv),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", export.to_xlsx),
}


@permission_required("items.view")
def item_export(request: HttpRequest, file_type: str) -> HttpResponse:
    """The items list as a file, with the same filters and columns the page would show."""
    if file_type not in EXPORTS:
        raise Http404
    seen = _visibility(request)
    form = ItemFilterForm(
        request.GET or None,
        business=request.business,
        show_stock=seen["show_stock"],
        show_value=seen["show_value"],
    )
    content_type, make = EXPORTS[file_type]
    content = make(request.business, form.filters(), seen, get_language() or "en")
    response = HttpResponse(content, content_type=content_type)
    today = timezone.localdate(timezone=ZoneInfo(request.business.timezone))
    name = f"items-{today:%Y-%m-%d}.{file_type}"
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response
