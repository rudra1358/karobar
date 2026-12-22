"""Pages that change stock: stock in, stock out, correct count, transfer, undo.

Each page needs an item. Opened from the item's page, the link carries it
(?item=<public ID>). Opened from Home, there is none yet, so the page first shows the
item picker: a search box whose results update as you type (htmx asks this same page
for just the results). Without JavaScript the search box still works as a form.

The views stay thin: the form checks what was typed, the stock service
(apps/inventory/stock.py) does the rest and its errors go next to the right box.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from apps.businesses.decorators import permission_required
from apps.businesses.idempotency import AlreadySaved
from apps.core.formatting import format_quantity

from . import item_list as listing
from . import stock
from .forms import CountForm, StockInForm, StockOutForm, TransferForm, UndoForm
from .models import Item, Location, MovementKind, StockLevel, StockMovement

PICKER_LIMIT = 20
HISTORY_PER_PAGE = 50


# --- Choosing the item ------------------------------------------------------------------


def _chosen_item(request) -> Item | None:
    """The item in ?item=, or None if there is none. 404 for an ID that isn't an item
    of this business, the same as for any other wrong ID."""
    public_id = request.GET.get("item")
    if not public_id:
        return None
    found = Item.objects.for_business(request.business).select_related("unit")
    try:
        return found.get(public_id=public_id)
    except (Item.DoesNotExist, ValidationError) as error:
        raise Http404 from error


def _picker(request, title: str) -> HttpResponse:
    """The item search for a stock page that was opened without an item."""
    query = request.GET.get("q", "").strip()[:100]
    show_stock = request.membership.has_perm("stock.view")
    found = []
    if query:
        filters = listing.Filters(search=query)
        found = list(listing.items(request.business, filters)[:PICKER_LIMIT])
    context = {
        "title": title,
        "query": query,
        "found": found,
        "show_stock": show_stock,
        "limit": PICKER_LIMIT,
    }
    if request.headers.get("HX-Request"):
        return render(request, "inventory/pick_item.html#results", context)
    return render(request, "inventory/pick_item.html", context)


def _quantity(item, value) -> str:
    return f"{format_quantity(value)} {item.unit.short}"


def _in_stock(business, item) -> str:
    total = sum(
        StockLevel.objects.for_business(business)
        .filter(item=item)
        .values_list("quantity", flat=True),
        start=0,
    )
    return _quantity(item, total)


def _save(request, form, call):
    """Run the stock service. Its ValidationError goes on the form; a second submit of
    the same form is a message, not an error. Returns the result, or None."""
    try:
        return call()
    except AlreadySaved:
        messages.info(request, _("This was already saved."))
        return AlreadySaved
    except stock.StockChanged:
        raise  # the count page handles this one itself
    except ValidationError as error:
        if hasattr(error, "error_dict"):
            for field, errors in error.error_dict.items():
                form.add_error(field if field in form.fields else None, errors)
        else:
            form.add_error(None, error)
        return None


def _done(request, item, text: str) -> HttpResponse:
    messages.success(
        request,
        f"{text} " + _("In stock now: %(amount)s.") % {"amount": _in_stock(request.business, item)},
    )
    return redirect("inventory:item_detail", public_id=item.public_id)


def _page(request, template, form, item, title, **extra) -> HttpResponse:
    return render(
        request,
        template,
        {
            "form": form,
            "item": item,
            "title": title,
            "in_stock": _in_stock(request.business, item),
            **extra,
        },
    )


# --- Stock in / out ---------------------------------------------------------------------


@permission_required("stock.adjust")
def stock_in(request: HttpRequest) -> HttpResponse:
    item = _chosen_item(request)
    if item is None:
        return _picker(request, _("Stock in"))
    show_price = request.membership.has_perm("prices.purchase.view")
    form = StockInForm(
        request.POST or None, business=request.business, item=item, show_price=show_price
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        saved = _save(
            request,
            form,
            lambda: stock.stock_in(
                business=request.business,
                by=request.user,
                item=item,
                location=data["location"],
                quantity=data["quantity"],
                unit_cost=data.get("unit_cost"),
                note=data["note"],
                key=data["form_key"],
            ),
        )
        if saved is AlreadySaved:
            return redirect("inventory:item_detail", public_id=item.public_id)
        if saved:
            text = _("Recorded %(amount)s in.") % {"amount": _quantity(item, data["quantity"])}
            return _done(request, item, text)
    return _page(request, "inventory/stock_in.html", form, item, _("Stock in"))


@permission_required("stock.adjust")
def stock_out(request: HttpRequest) -> HttpResponse:
    item = _chosen_item(request)
    if item is None:
        return _picker(request, _("Stock out"))
    form = StockOutForm(request.POST or None, business=request.business, item=item)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        saved = _save(
            request,
            form,
            lambda: stock.stock_out(
                business=request.business,
                by=request.user,
                item=item,
                location=data["location"],
                quantity=data["quantity"],
                reason=data["reason"],
                note=data["note"],
                key=data["form_key"],
            ),
        )
        if saved is AlreadySaved:
            return redirect("inventory:item_detail", public_id=item.public_id)
        if saved:
            text = _("Recorded %(amount)s out.") % {"amount": _quantity(item, data["quantity"])}
            return _done(request, item, text)
    return _page(request, "inventory/stock_out.html", form, item, _("Stock out"))


# --- Correct count ----------------------------------------------------------------------


@permission_required("stock.count")
def stock_count(request: HttpRequest) -> HttpResponse:
    """The app shows what it thinks is at one location; the person types what they
    counted there. The figure shown travels with the form (`expected`), so a stock
    change made meanwhile isn't overwritten by a difference worked out from an old figure.

    With several locations, the location is chosen first (?location=), so the figure
    shown is always the one for the place being counted."""
    item = _chosen_item(request)
    if item is None:
        return _picker(request, _("Correct count"))
    business = request.business
    locations = Location.objects.for_business(business).filter(is_archived=False)
    locations = list(locations.order_by("-is_default", "name"))
    chosen = next(
        (place for place in locations if str(place.public_id) == request.GET.get("location")),
        locations[0],
    )
    level = StockLevel.objects.for_business(business).filter(item=item, location=chosen).first()
    shown = level.quantity if level else 0
    form = CountForm(
        request.POST or None,
        business=business,
        item=item,
        initial={"location": chosen, "expected": shown},
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            saved = _save(
                request,
                form,
                lambda: stock.correct_count(
                    business=business,
                    by=request.user,
                    item=item,
                    location=data["location"],
                    counted=data["counted"],
                    expected=data["expected"],
                    note=data["note"],
                    key=data["form_key"],
                ),
            )
        except stock.StockChanged as changed:
            # Show the new figure and keep what they typed; they check and save again.
            fresh = form.data.copy()
            fresh["expected"] = str(changed.current)
            form = CountForm(fresh, business=business, item=item)
            form.is_valid()
            form.add_error("counted", changed.messages[0])
            shown = changed.current
        else:
            if saved is AlreadySaved:
                return redirect("inventory:item_detail", public_id=item.public_id)
            if not form.errors:
                difference = data["counted"] - data["expected"]
                if difference == 0:
                    text = _("The count matches the app: nothing to change.")
                elif difference > 0:
                    text = _("Count saved: %(amount)s more than the app showed.") % {
                        "amount": _quantity(item, difference)
                    }
                else:
                    text = _("Count saved: %(amount)s fewer than the app showed.") % {
                        "amount": _quantity(item, -difference)
                    }
                return _done(request, item, text)
    return _page(
        request,
        "inventory/stock_count.html",
        form,
        item,
        _("Correct count"),
        locations=locations,
        chosen=chosen,
        shown=_quantity(item, shown),
    )


# --- Transfer ---------------------------------------------------------------------------


@permission_required("stock.adjust")
def stock_transfer(request: HttpRequest) -> HttpResponse:
    item = _chosen_item(request)
    if item is None:
        return _picker(request, _("Move stock"))
    form = TransferForm(request.POST or None, business=request.business, item=item)
    if not form.several_locations:
        return _page(request, "inventory/stock_transfer.html", None, item, _("Move stock"))
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        saved = _save(
            request,
            form,
            lambda: stock.transfer(
                business=request.business,
                by=request.user,
                item=item,
                from_location=data["from_location"],
                to_location=data["to_location"],
                quantity=data["quantity"],
                note=data["note"],
                key=data["form_key"],
            ),
        )
        if saved is AlreadySaved:
            return redirect("inventory:item_detail", public_id=item.public_id)
        if saved:
            text = _("Moved %(amount)s from %(from)s to %(to)s.") % {
                "amount": _quantity(item, data["quantity"]),
                "from": data["from_location"].name,
                "to": data["to_location"].name,
            }
            return _done(request, item, text)
    return _page(request, "inventory/stock_transfer.html", form, item, _("Move stock"))


# --- The ledger and undo ----------------------------------------------------------------


def movements_for(business, item):
    """An item's entries, newest first, each knowing whether it can still be undone."""
    undone = StockMovement.objects.for_business(business).filter(reverses=OuterRef("pk"))
    return (
        StockMovement.objects.for_business(business)
        .filter(item=item)
        .select_related("location", "created_by")
        .annotate(undone=Exists(undone))
        .order_by("-id")
    )


def can_undo(movement) -> bool:
    return not movement.undone and movement.kind not in (
        MovementKind.REVERSAL,
        MovementKind.PURCHASE_RECEIPT,
    )


@permission_required("stock.view")
def item_history(request: HttpRequest, public_id) -> HttpResponse:
    item = get_object_or_404(
        Item.objects.for_business(request.business).select_related("unit"), public_id=public_id
    )
    page = Paginator(movements_for(request.business, item), HISTORY_PER_PAGE).get_page(
        request.GET.get("page")
    )
    return render(
        request,
        "inventory/item_history.html",
        {
            "item": item,
            "page": page,
            "rows": [(m, can_undo(m)) for m in page],
            **ledger_context(request),
        },
    )


def ledger_context(request) -> dict:
    """What the ledger rows need to know about the reader and the business."""
    return {
        "can_undo": request.membership.has_perm("stock.count"),
        "show_price": request.membership.has_perm("prices.purchase.view"),
        "can_open_receipts": request.membership.has_perm("purchasing.receive")
        or request.membership.has_perm("purchasing.po.view"),
        "several_locations": Location.objects.for_business(request.business).count() > 1,
        "zone": request.business.timezone,
    }


@permission_required("stock.count")
def movement_undo(request: HttpRequest, public_id) -> HttpResponse:
    """Confirm, then undo one entry: every movement of its posting (a transfer's two)."""
    business = request.business
    movement = get_object_or_404(
        StockMovement.objects.for_business(business).select_related("item__unit"),
        public_id=public_id,
    )
    item = movement.item
    posting = list(
        StockMovement.objects.for_business(business)
        .filter(posting=movement.posting)
        .select_related("location", "item__unit", "created_by")
        .order_by("id")
    )
    form = UndoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        saved = _save(
            request,
            form,
            lambda: stock.undo(
                business=business,
                by=request.user,
                movement=movement,
                note=form.cleaned_data["note"],
                key=form.cleaned_data["form_key"],
            ),
        )
        if saved is AlreadySaved:
            return redirect("inventory:item_detail", public_id=item.public_id)
        if saved:
            return _done(request, item, _("The entry is undone."))
    return render(
        request,
        "inventory/movement_undo.html",
        {"form": form, "item": item, "posting": posting, "zone": business.timezone},
    )
