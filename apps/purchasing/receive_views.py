"""Pages for receiving goods: what is waiting, receive an order, goods without an order, the
list of receipts, one receipt, its bill, and undo.

Who may do what:
- purchasing.receive: receive goods, and fill in bill details later. Staff have it.
- purchasing.po.view: may also look at receipts (an accountant checks them against bills).
- purchasing.po.manage: undo a receipt.
- prices.purchase.view: rates, amounts, and the photo of the bill, which shows prices too.
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _

from apps.businesses.decorators import permission_required
from apps.businesses.idempotency import AlreadySaved
from apps.businesses.numbering import business_today
from apps.core import uploads
from apps.inventory.models import Item
from apps.suppliers.models import Supplier

from . import receiving
from .forms import ReasonForm
from .models import SENT_STATUSES, GoodsReceipt, OrderStatus, PurchaseOrder
from .orders import LineProblem
from .receive_forms import (
    BillForm,
    ReceiptFilterForm,
    ReceiveForm,
    all_valid,
    order_arrivals,
    order_rows,
    walk_in_arrivals,
    walk_in_row,
    walk_in_rows,
)
from .views import (
    PICKER_LIMIT,
    _add_errors,
    _by_id,
    _can,
    _find_items,
    _handle_editing_buttons,
    _line_errors,
    _pick_supplier,
)

PER_PAGE = 50
RECENT = 5
SEES_RECEIPTS = ("purchasing.receive", "purchasing.po.view")


def _show_price(request) -> bool:
    return _can(request, "prices.purchase.view")


def _receipts(request):
    return GoodsReceipt.objects.for_business(request.business).select_related(
        "supplier", "order", "location"
    )


def _receipt(request, public_id) -> GoodsReceipt:
    return get_object_or_404(_receipts(request), public_id=public_id)


def recent_receipts(request, **filters) -> dict | None:
    """The latest receipts of an order or a supplier, for their pages; None for someone who
    may not see receipts."""
    if not any(_can(request, code) for code in SEES_RECEIPTS):
        return None
    found = _receipts(request).filter(**filters).order_by("-received_date", "-pk")
    return {"receipts": list(found[:10]), "show_price": _show_price(request)}


# --- What is waiting -------------------------------------------------------------------------


@permission_required("purchasing.receive")
def receive_home(request: HttpRequest) -> HttpResponse:
    """Orders waiting for goods, the ones expected first at the top. No prices here: this is
    the page staff use."""
    query = request.GET.get("q", "").strip()[:100]
    waiting = (
        PurchaseOrder.objects.for_business(request.business)
        .filter(status__in=SENT_STATUSES)
        .select_related("supplier")
        .annotate(due=Count("lines", filter=Q(lines__received__lt=F("lines__quantity"))))
        .order_by(F("expected_date").asc(nulls_last=True), "order_date", "pk")
    )
    has_waiting = waiting.exists()
    for word in query.split():
        waiting = waiting.filter(
            Q(number__icontains=word) | Q(supplier__search_text__icontains=word)
        )
    context = {
        "query": query,
        "page": Paginator(waiting, PER_PAGE).get_page(request.GET.get("page")),
        "has_waiting": has_waiting,
        "today": business_today(request.business),
        "recent": list(_receipts(request).order_by("-pk")[:RECENT]),
        "show_price": _show_price(request),
    }
    return render(request, "purchasing/receive_home.html", context)


# --- Receiving -------------------------------------------------------------------------------


def _save(form, rows, call):
    """Run the service; put its complaints next to the right box. None if it failed."""
    try:
        return call()
    except LineProblem as problem:
        row = rows[problem.index]
        if problem.field in row.form.fields and problem.field != "item":
            row.form.add_error(problem.field, problem.message)
        else:
            row.error = problem.message
    except ValidationError as error:
        _add_errors(form, error)
    return None


def _saved(request, receipt: GoodsReceipt) -> HttpResponse:
    text = _("%(number)s is saved. The goods are in stock.") % {"number": receipt.number}
    if receipt.order_id and receipt.order.status == OrderStatus.RECEIVED:
        text += " " + _("Everything on %(order)s has come.") % {"order": receipt.order.number}
    messages.success(request, text)
    _warn_same_bill(request, receipt)
    return redirect("purchasing:receipt_detail", public_id=receipt.public_id)


def _warn_same_bill(request, receipt: GoodsReceipt) -> None:
    other = receiving.same_bill(receipt)
    if other is not None:
        messages.warning(
            request,
            _(
                "%(other)s from this supplier has the same bill number. If the goods were "
                "entered twice, undo one of them."
            )
            % {"other": other.number},
        )


def _again(request) -> HttpResponse:
    messages.info(request, _("This was already saved."))
    return redirect("purchasing:receipt_list")


@permission_required("purchasing.receive")
def receive_order(request: HttpRequest, public_id) -> HttpResponse:
    business = request.business
    order = get_object_or_404(
        PurchaseOrder.objects.for_business(business).select_related("supplier", "deliver_to"),
        public_id=public_id,
    )
    if order.status not in SENT_STATUSES:
        messages.info(
            request,
            _("%(number)s isn't waiting for goods.") % {"number": order.number or _("This order")},
        )
        return redirect("purchasing:receive_home")
    over_allowed = business.allow_over_receiving
    form = ReceiveForm(
        request.POST or None,
        request.FILES or None,
        business=business,
        show_price=_show_price(request),
        ask_over_reason=over_allowed,
        initial={"location": None if order.deliver_to.is_archived else order.deliver_to},
    )
    rows = order_rows(order, request.POST or None, over_allowed=over_allowed)
    if request.method == "POST" and all([form.is_valid(), all_valid(rows)]):
        try:
            receipt = _save(
                form,
                rows,
                lambda: receiving.receive_order(
                    order=order,
                    by=request.user,
                    location=form.cleaned_data["location"],
                    arrivals=order_arrivals(rows),
                    details=form.details(),
                    over_reason=form.cleaned_data.get("over_reason", ""),
                    photo=form.cleaned_data["bill_photo"],
                    key=form.cleaned_data["form_key"],
                ),
            )
        except AlreadySaved:
            return _again(request)
        if receipt is not None:
            return _saved(request, receipt)
    context = {
        "order": order,
        "form": form,
        "rows": rows,
        "line_errors": _line_errors(rows),
        "photo_again": bool(request.FILES),
    }
    return render(request, "purchasing/receive_order.html", context)


@permission_required("purchasing.receive")
def receive_new(request: HttpRequest) -> HttpResponse:
    """Goods bought without an order: choose the supplier, then add what came."""
    business = request.business
    chosen = request.POST.get("supplier") or request.GET.get("supplier")
    if not chosen:
        return _pick_supplier(request, purpose="receive")
    supplier = _by_id(Supplier.objects.for_business(business).filter(is_archived=False), chosen)
    if supplier is None:
        raise Http404
    show_price = _show_price(request)

    def make_row(business, item):
        return walk_in_row(business, item, show_price=show_price)

    results, query = None, ""
    if request.method == "POST":
        form = ReceiveForm(request.POST, request.FILES, business=business, show_price=show_price)
        rows = walk_in_rows(business, request.POST, show_price=show_price)
        handled, results, query = _handle_editing_buttons(request, rows, make_row)
        if not handled:
            try:
                receipt = _receive_walk_in(request, form, rows, supplier)
            except AlreadySaved:
                return _again(request)
            if receipt is not None:
                return _saved(request, receipt)
    else:
        form = ReceiveForm(business=business, show_price=show_price)
        rows = []
    context = {
        "form": form,
        "rows": rows,
        "supplier": supplier,
        "line_errors": _line_errors(rows),
        "results": results,
        "query": query,
        "limit": PICKER_LIMIT,
        "photo_again": bool(request.FILES),
    }
    return render(request, "purchasing/receive_new.html", context)


def _receive_walk_in(request, form, rows, supplier) -> GoodsReceipt | None:
    form_ok, rows_ok = form.is_valid(), all_valid(rows)
    if form_ok and not rows:
        form.add_error(None, _("Add at least one item."))
    if not (form_ok and rows_ok and rows):
        return None
    return _save(
        form,
        rows,
        lambda: receiving.receive_walk_in(
            business=request.business,
            by=request.user,
            supplier=supplier,
            location=form.cleaned_data["location"],
            arrivals=walk_in_arrivals(rows),
            details=form.details(),
            photo=form.cleaned_data["bill_photo"],
            key=form.cleaned_data["form_key"],
        ),
    )


@permission_required("purchasing.receive")
def receive_items(request: HttpRequest) -> HttpResponse:
    """For the page above, with htmx: items matching ?q=, or the block for one new line when
    ?item= is given."""
    business = request.business
    item = _by_id(
        Item.objects.for_business(business).filter(is_archived=False), request.GET.get("item")
    )
    if item is not None:
        row = walk_in_row(business, item, show_price=_show_price(request))
        return render(request, "purchasing/receive_line.html", {"row": row})
    query = request.GET.get("q", "").strip()[:100]
    context = {"query": query, "results": _find_items(business, query), "limit": PICKER_LIMIT}
    return render(request, "purchasing/item_results.html", {**context, "receiving": True})


# --- Receipts --------------------------------------------------------------------------------


@permission_required(*SEES_RECEIPTS)
def receipt_list(request: HttpRequest) -> HttpResponse:
    form = ReceiptFilterForm(request.GET or None)
    search = form.value()
    supplier = _by_id(Supplier.objects.for_business(request.business), request.GET.get("supplier"))
    found = _receipts(request)
    if supplier is not None:
        found = found.filter(supplier=supplier)
    for word in search.split():
        found = found.filter(
            Q(number__icontains=word)
            | Q(bill_number__icontains=word)
            | Q(order__number__icontains=word)
            | Q(supplier__search_text__icontains=word)
        )
    page = Paginator(found.order_by("-received_date", "-pk"), PER_PAGE).get_page(
        request.GET.get("page")
    )
    query = request.GET.copy()
    query.pop("page", None)
    context = {
        "form": form,
        "page": page,
        "supplier": supplier,
        "filtered": bool(search or supplier),
        "has_receipts": bool(page.object_list) or _receipts(request).exists(),
        "query": query.urlencode(),
        "show_price": _show_price(request),
        "can_receive": _can(request, "purchasing.receive"),
    }
    return render(request, "purchasing/receipt_list.html", context)


@permission_required(*SEES_RECEIPTS)
def receipt_detail(request: HttpRequest, public_id) -> HttpResponse:
    receipt = _receipt(request, public_id)
    show_price = _show_price(request)
    context = {
        "receipt": receipt,
        "lines": list(receipt.lines.select_related("unit")),
        "show_price": show_price,
        "differs": show_price
        and None not in (receipt.worked_out, receipt.bill_amount)
        and receipt.worked_out != receipt.bill_amount,
        "several_locations": not ReceiveForm(business=request.business, show_price=False).one_place,
        "can_open_order": receipt.order_id and _can(request, "purchasing.po.view"),
        "can_change": _can(request, "purchasing.receive") and not receipt.is_undone,
        "can_undo": _can(request, "purchasing.po.manage") and not receipt.is_undone,
        "zone": request.business.timezone,
    }
    return render(request, "purchasing/receipt_detail.html", context)


@permission_required("purchasing.receive")
def receipt_bill(request: HttpRequest, public_id) -> HttpResponse:
    """Fill in the bill later (goods often come with only a challan), or put it right."""
    receipt = _receipt(request, public_id)
    if receipt.is_undone:
        messages.info(request, _("This receipt was undone, so it can't be changed."))
        return redirect("purchasing:receipt_detail", public_id=receipt.public_id)
    form = BillForm(
        request.POST or None,
        request.FILES or None,
        show_price=_show_price(request),
        initial={
            "bill_number": receipt.bill_number,
            "bill_date": receipt.bill_date,
            "bill_amount": receipt.bill_amount,
            "notes": receipt.notes,
        },
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            changed = receiving.change_bill(
                receipt=receipt,
                by=request.user,
                bill_number=data["bill_number"],
                bill_date=data["bill_date"],
                notes=data["notes"],
                bill_amount=data.get("bill_amount", receiving.UNSEEN),
                photo=data["bill_photo"],
            )
        except ValidationError as error:
            _add_errors(form, error)
        else:
            messages.success(request, _("The bill details are saved."))
            _warn_same_bill(request, changed)
            return redirect("purchasing:receipt_detail", public_id=receipt.public_id)
    context = {"receipt": receipt, "form": form, "photo_again": bool(request.FILES)}
    return render(request, "purchasing/receipt_bill.html", context)


@permission_required("prices.purchase.view")
def receipt_photo(request: HttpRequest, public_id) -> HttpResponse:
    """The bill's photo or PDF, straight from the private storage."""
    receipt = _receipt(request, public_id)
    if not receipt.bill_file:
        raise Http404
    return uploads.serve(receipt.bill_file, receipt.number.replace("/", "-"))


@permission_required("purchasing.po.manage")
def receipt_undo(request: HttpRequest, public_id) -> HttpResponse:
    receipt = _receipt(request, public_id)
    if receipt.is_undone:
        messages.info(request, _("This receipt has already been undone."))
        return redirect("purchasing:receipt_detail", public_id=receipt.public_id)
    form = ReasonForm(
        request.POST or None,
        label=_("Why undo it?"),
        help_text=_("For example: these goods were for another order."),
        required_message=_("Say why the receipt is undone"),
    )
    if request.method == "POST" and form.is_valid():
        try:
            receiving.undo_receipt(
                receipt=receipt, by=request.user, reason=form.cleaned_data["reason"]
            )
        except ValidationError as error:
            _add_errors(form, error)
        else:
            messages.success(
                request,
                _("%(number)s is undone. The goods are out of stock again.")
                % {"number": receipt.number},
            )
            return redirect("purchasing:receipt_detail", public_id=receipt.public_id)
    context = {
        "receipt": receipt,
        "form": form,
        "lines": list(receipt.lines.select_related("unit")),
    }
    return render(request, "purchasing/receipt_undo.html", context)
