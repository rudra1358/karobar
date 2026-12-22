"""Purchase order pages: the list, new and change (one form), the order's page and its
actions (send, approve, send back, cancel, close short, delete a draft).

Who may do what (apps/businesses/permissions.py):
- purchasing.po.view: the list and an order's page.
- purchasing.po.manage: make, change, send, cancel, close short, delete drafts.
- purchasing.po.approve: approve and send back. With it, big orders go straight out.

The order form works without JavaScript: adding a line, finding an item and removing a
line are ordinary submit buttons that come back to the same page. With JavaScript,
htmx does the same in place and keeps the totals live (editor.py explains the flow).
"""

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST, require_safe

from apps.accounts.middleware import otp_exempt
from apps.businesses.decorators import permission_required
from apps.businesses.idempotency import AlreadySaved, OnceForm
from apps.businesses.numbering import business_today
from apps.core.ratelimit import ratelimit
from apps.inventory import item_list as listing
from apps.inventory.models import Item, Location
from apps.suppliers.models import Supplier
from apps.suppliers.views import find as find_suppliers

from . import editor, orders, payments, pdf, sharing
from .forms import FilterForm, OrderForm, ReasonForm
from .models import FINISHED_STATUSES, OPEN_STATUSES, SENT_STATUSES, OrderStatus, PurchaseOrder

PER_PAGE = 50
PICKER_LIMIT = 20


class NewOrderForm(OnceForm, OrderForm):
    pass


def _can(request, code: str) -> bool:
    return request.membership.has_perm(code)


def _orders(request):
    return PurchaseOrder.objects.for_business(request.business).select_related(
        "supplier", "deliver_to"
    )


def _order(request, public_id) -> PurchaseOrder:
    return get_object_or_404(_orders(request), public_id=public_id)


def _by_id(queryset, public_id):
    """The object with this public ID, or None (also for text that isn't an ID)."""
    if not public_id:
        return None
    try:
        return queryset.filter(public_id=public_id).first()
    except ValidationError:
        return None


def deliveries_due(business) -> Q:
    """Orders whose goods should have come by today, and haven't all."""
    return Q(status__in=SENT_STATUSES, expected_date__lte=business_today(business))


def home_figures(request) -> dict:
    """Home's purchases part: what needs someone's attention today. Each number opens the
    list it counts."""
    found = {}
    if _can(request, "purchasing.po.approve"):
        found["approvals"] = _orders(request).filter(status=OrderStatus.PENDING_APPROVAL).count()
    can_view, can_receive = (
        _can(request, "purchasing.po.view"),
        _can(request, "purchasing.receive"),
    )
    if can_view or can_receive:
        found["deliveries"] = _orders(request).filter(deliveries_due(request.business)).count()
        found["deliveries_url"] = (
            reverse("purchasing:receive_home")
            if can_receive
            else f"{reverse('purchasing:order_list')}?show=due"
        )
    return found


# --- The list --------------------------------------------------------------------------------


@permission_required("purchasing.po.view")
def order_list(request: HttpRequest) -> HttpResponse:
    business = request.business
    form = FilterForm(request.GET or None)
    search, show = form.values()
    supplier = _by_id(Supplier.objects.for_business(business), request.GET.get("supplier"))
    found = _orders(request)
    if supplier is not None:
        found = found.filter(supplier=supplier)
    if show == "approval":
        found = found.filter(status=OrderStatus.PENDING_APPROVAL)
    elif show == "due":
        found = found.filter(deliveries_due(business))
    elif show == "draft":
        found = found.filter(status=OrderStatus.DRAFT)
    elif show == "finished":
        found = found.filter(status__in=FINISHED_STATUSES)
    elif show != "all":
        found = found.filter(status__in=(OrderStatus.PENDING_APPROVAL, *OPEN_STATUSES))
    for word in search.split():
        found = found.filter(Q(number__icontains=word) | Q(supplier__search_text__icontains=word))
    found = found.order_by("-order_date", "-created_at", "-pk")
    page = Paginator(found, PER_PAGE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    waiting = 0
    if _can(request, "purchasing.po.approve"):
        waiting = _orders(request).filter(status=OrderStatus.PENDING_APPROVAL).count()
    context = {
        "form": form,
        "page": page,
        "search": search,
        "show": show,
        "show_label": dict(FilterForm.SHOW).get(show, "") if show else "",
        "supplier": supplier,
        "query": query.urlencode(),
        "filtered": bool(search or show or supplier),
        "has_orders": bool(page.object_list) or _orders(request).exists(),
        "waiting": waiting,
        "can_manage": _can(request, "purchasing.po.manage"),
    }
    return render(request, "purchasing/order_list.html", context)


# --- Making and changing an order ------------------------------------------------------------


def _pick_supplier(request, order=None, *, purpose: str = "") -> HttpResponse:
    """Step 1 of a new order, of goods without an order (purpose="receive") and of a
    payment (purpose="pay"): which supplier?"""
    query = request.GET.get("q", "").strip()[:100]
    found = find_suppliers(request.business, query, language=get_language() or "en")
    if purpose == "pay":
        found = payments.with_due(found, request.business)
    context = {
        "order": order,
        "query": query,
        "found": found[:PICKER_LIMIT],
        "limit": PICKER_LIMIT,
        "has_suppliers": Supplier.objects.for_business(request.business)
        .filter(is_archived=False)
        .exists(),
        "can_add": _can(request, "suppliers.manage"),
        "receiving": purpose == "receive",
        "paying": purpose == "pay",
        # "Create order" on an item's page: keep the item while the supplier is chosen.
        "item": _by_id(
            Item.objects.for_business(request.business).filter(is_archived=False),
            "" if purpose else request.GET.get("item"),
        ),
    }
    if request.headers.get("HX-Request"):
        return render(request, "purchasing/pick_supplier.html#results", context)
    return render(request, "purchasing/pick_supplier.html", context)


def _form_context(request, form, rows, *, order=None, supplier=None, results=None, query=""):
    business = request.business
    can_approve = _can(request, "purchasing.po.approve")
    place = form.cleaned_data.get("deliver_to") if form.is_bound and form.is_valid() else None
    if place is None:
        place = _by_id(Location.objects.for_business(business), form["deliver_to"].value())
    if place is None:
        place = Location.objects.for_business(business).filter(is_default=True).first()
    mode, totals = editor.work_out(business, supplier, place, rows)
    limit = business.po_approval_limit
    return {
        "form": form,
        "rows": rows,
        "line_errors": _line_errors(rows),
        "next_revision": order.revision + 1 if order is not None else 1,
        "order": order,
        "supplier": supplier,
        "mode": mode,
        "totals": totals,
        "line_count": len(rows),
        "needs_approval": limit is not None and totals.grand_total >= limit and not can_approve,
        "revising": order is not None and order.status in SENT_STATUSES,
        "results": results,
        "query": query,
        "one_place": form.fields["deliver_to"].queryset.count() == 1,
    }


def _line_errors(rows) -> list[dict]:
    """Every line's mistakes, for the summary at the top: "Line 2: Enter the rate"."""
    found = []
    for number, row in enumerate(rows, start=1):
        messages_here = [(row.prefix, row.error)] if row.error else []
        if row.form.is_bound:
            for name, errors in row.form.errors.items():
                anchor = row.form[name].auto_id if name in row.form.fields else row.prefix
                messages_here += [(anchor, error) for error in errors]
        for anchor, text in messages_here:
            found.append(
                {
                    "anchor": anchor,
                    "text": _("Line %(number)s: %(error)s") % {"number": number, "error": text},
                }
            )
    return found


def _find_items(business, query: str):
    if len(query) < 2:
        return []
    filters = listing.Filters(search=query)
    return list(listing.items(business, filters, language=get_language() or "en")[:PICKER_LIMIT])


def _handle_editing_buttons(request, rows, make_row=editor.new_row) -> tuple[bool, list, str]:
    """The buttons that only change the page, not the order: find items, add one,
    remove one. Returns (handled, search results, search text)."""
    business = request.business
    query = request.POST.get("q", "").strip()[:100]
    if "refresh" in request.POST:  # Enter in a box, without JavaScript
        return True, None, query
    if "find" in request.POST:
        return True, _find_items(business, query), query
    if "add_item" in request.POST:
        item = _by_id(
            Item.objects.for_business(business).filter(is_archived=False),
            request.POST["add_item"],
        )
        if item is not None and len(rows) < orders.MAX_LINES:
            rows.append(make_row(business, item))
        return True, None, ""
    if "remove" in request.POST:
        rows[:] = [row for row in rows if row.key != request.POST["remove"]]
        return True, None, ""
    return False, None, query


def _place(request, order: PurchaseOrder) -> None:
    """Send a draft on: to the supplier, or for approval when it needs one."""
    can_approve = _can(request, "purchasing.po.approve")
    if orders.needs_approval(order, can_approve=can_approve):
        order = orders.submit_for_approval(order=order, by=request.user)
        messages.success(
            request,
            _("%(number)s is waiting for approval. Someone who can approve orders will see it.")
            % {"number": order.number},
        )
    else:
        order = orders.mark_sent(order=order, by=request.user, can_approve=can_approve)
        messages.success(request, _("%(number)s is marked as sent.") % {"number": order.number})


def _add_errors(form, error: ValidationError) -> None:
    if hasattr(error, "error_dict"):
        for field, errors in error.error_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, error)


def _save(form, rows, call):
    """Run the service; put its complaints next to the right box. None if it failed."""
    try:
        return call()
    except orders.LineProblem as problem:
        editor.add_problem(rows, problem)
    except ValidationError as error:
        _add_errors(form, error)
    return None


def _ready(form, rows) -> bool:
    """Both the order's boxes and every line are filled in right (all are checked, so
    every mistake shows at once)."""
    form_ok = form.is_valid()
    rows_ok = editor.all_valid(rows)
    if form_ok and not rows:
        form.add_error(None, _("Add at least one item to the order."))
        return False
    return form_ok and rows_ok


def _supplier_for(request, order=None):
    """The supplier the form is for: from the form, the address, or the order."""
    chosen = request.POST.get("supplier") or request.GET.get("supplier")
    if chosen:
        supplier = _by_id(Supplier.objects.for_business(request.business), chosen)
        if supplier is None:
            raise Http404
        return supplier
    return order.supplier if order is not None else None


@permission_required("purchasing.po.manage")
def order_create(request: HttpRequest) -> HttpResponse:
    business = request.business
    supplier = _supplier_for(request)
    if supplier is None:
        return _pick_supplier(request)
    if request.method == "POST":
        form = NewOrderForm(request.POST, business=business)
        rows = editor.rows_from_post(business, request.POST)
        handled, results, query = _handle_editing_buttons(request, rows)
        if not handled:
            try:
                order = _create(request, form, rows, supplier)
            except AlreadySaved:
                messages.info(request, _("This order was already saved."))
                return redirect("purchasing:order_list")
            if order is not None:
                return redirect("purchasing:order_detail", public_id=order.public_id)
        context = _form_context(
            request, form, rows, supplier=supplier, results=results, query=query
        )
        return render(request, "purchasing/order_form.html", context)
    default = Location.objects.for_business(business).filter(is_default=True).first()
    form = NewOrderForm(
        business=business,
        initial={
            "supplier": supplier.public_id,
            "deliver_to": default.public_id if default else None,
            "language": business.default_language,
            "terms": business.po_terms,
        },
    )
    rows = []
    item = _by_id(
        Item.objects.for_business(business).filter(is_archived=False), request.GET.get("item")
    )
    if item is not None:
        rows.append(editor.new_row(business, item))
    return render(
        request, "purchasing/order_form.html", _form_context(request, form, rows, supplier=supplier)
    )


def _create(request, form, rows, supplier):
    if not _ready(form, rows):
        return None
    data = form.cleaned_data
    order = _save(
        form,
        rows,
        lambda: orders.create_order(
            business=request.business,
            by=request.user,
            supplier=supplier,
            deliver_to=data["deliver_to"],
            lines=editor.line_inputs(rows),
            expected_date=data["expected_date"],
            notes=data["notes"],
            terms=data["terms"],
            language=data["language"],
            key=data["form_key"],
        ),
    )
    if order is None:
        return None
    if request.POST.get("action") == "send":
        _send_after_save(request, order)
    else:
        messages.success(request, _("The draft order is saved."))
    return order


def _send_after_save(request, order):
    try:
        _place(request, order)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))


@permission_required("purchasing.po.manage")
def order_edit(request: HttpRequest, public_id) -> HttpResponse:
    business = request.business
    order = _order(request, public_id)
    if order.status in FINISHED_STATUSES:
        messages.info(request, _("This order is finished and can't be changed."))
        return redirect("purchasing:order_detail", public_id=order.public_id)
    revising = order.status in SENT_STATUSES
    if not revising and "pick" in request.GET:
        return _pick_supplier(request, order)
    supplier = order.supplier if revising else _supplier_for(request, order)
    if request.method == "POST":
        form = OrderForm(request.POST, business=business, order=order)
        rows = editor.rows_from_post(business, request.POST, order)
        handled, results, query = _handle_editing_buttons(request, rows)
        if not handled and _change(request, form, rows, order, supplier):
            return redirect("purchasing:order_detail", public_id=order.public_id)
        context = _form_context(
            request, form, rows, order=order, supplier=supplier, results=results, query=query
        )
        return render(request, "purchasing/order_form.html", context)
    form = OrderForm(
        business=business,
        order=order,
        initial={
            "supplier": supplier.public_id,
            "deliver_to": order.deliver_to.public_id,
            "expected_date": order.expected_date,
            "notes": order.notes,
            "terms": order.terms,
            "language": order.language,
        },
    )
    rows = editor.rows_from_order(order)
    context = _form_context(request, form, rows, order=order, supplier=supplier)
    return render(request, "purchasing/order_form.html", context)


def _change(request, form, rows, order, supplier) -> bool:
    if not _ready(form, rows):
        return False
    data = form.cleaned_data
    fields = {
        "deliver_to": data["deliver_to"],
        "expected_date": data["expected_date"],
        "notes": data["notes"],
        "terms": data["terms"],
        "language": data["language"],
    }
    if order.status not in SENT_STATUSES:
        fields["supplier"] = supplier
    changed = _save(
        form,
        rows,
        lambda: orders.change_order(
            order=order,
            by=request.user,
            lines=editor.line_inputs(rows),
            can_approve=_can(request, "purchasing.po.approve"),
            reason=data.get("reason", ""),
            **fields,
        ),
    )
    if changed is None:
        return False
    if changed.status in SENT_STATUSES or changed.status in FINISHED_STATUSES:
        messages.success(
            request,
            _("%(number)s is changed. It is now revision %(revision)s.")
            % {"number": changed.number, "revision": changed.revision},
        )
    elif request.POST.get("action") == "send":
        _send_after_save(request, changed)
    else:
        messages.success(request, _("The order is saved."))
    return True


@permission_required("purchasing.po.manage")
def order_items(request: HttpRequest) -> HttpResponse:
    """For the order form, with htmx: items matching ?q=, or the block for one new
    line when ?item= is given."""
    business = request.business
    item = _by_id(
        Item.objects.for_business(business).filter(is_archived=False), request.GET.get("item")
    )
    if item is not None:
        return render(
            request, "purchasing/order_line.html", {"row": editor.new_row(business, item)}
        )
    query = request.GET.get("q", "").strip()[:100]
    context = {"results": _find_items(business, query), "query": query, "limit": PICKER_LIMIT}
    return render(request, "purchasing/item_results.html", context)


@require_POST
@permission_required("purchasing.po.manage")
def order_totals(request: HttpRequest) -> HttpResponse:
    """The "Check the total" section, worked out from the form as it is now (htmx)."""
    business = request.business
    order = _by_id(_orders(request), request.POST.get("order"))
    supplier = _by_id(Supplier.objects.for_business(business), request.POST.get("supplier"))
    form = OrderForm(request.POST, business=business, order=order)
    rows = editor.rows_from_post(business, request.POST, order)
    context = _form_context(request, form, rows, order=order, supplier=supplier)
    context["oob"] = True
    return render(request, "purchasing/order_totals.html", context)


# --- An order's page and its actions ---------------------------------------------------------


@permission_required("purchasing.po.view")
def order_detail(request: HttpRequest, public_id) -> HttpResponse:
    from .receive_views import recent_receipts  # that module imports this one

    order = _order(request, public_id)
    lines = list(order.lines.select_related("item", "unit").order_by("position", "pk"))
    can_manage = _can(request, "purchasing.po.manage")
    can_approve = _can(request, "purchasing.po.approve")
    status = order.status
    context = {
        "order": order,
        "lines": lines,
        "totals": order,
        "mode": order.tax_mode,
        "revisions": list(order.revisions.order_by("-revision")),
        "show_received": status in (*SENT_STATUSES, *FINISHED_STATUSES),
        "can_edit": can_manage and status not in FINISHED_STATUSES,
        "can_send": can_manage and status in (OrderStatus.DRAFT, OrderStatus.APPROVED),
        "send_needs_approval": status == OrderStatus.DRAFT
        and orders.needs_approval(order, can_approve=can_approve),
        "can_approve": can_approve and status == OrderStatus.PENDING_APPROVAL,
        "can_cancel": can_manage
        and status not in FINISHED_STATUSES
        and status != OrderStatus.PARTLY_RECEIVED
        and not (status == OrderStatus.DRAFT and not order.number),
        "can_close": can_manage and status == OrderStatus.PARTLY_RECEIVED,
        "can_delete": can_manage and status == OrderStatus.DRAFT and not order.number,
        "limit": order.business.po_approval_limit,
        "no_rate": sum(1 for line in lines if not line.rate)
        if status not in (*SENT_STATUSES, *FINISHED_STATUSES)
        else 0,
        "share": sharing.page_context(request, order),
        "can_receive": _can(request, "purchasing.receive") and status in SENT_STATUSES,
        "received": recent_receipts(request, order=order),
        "money": payments.order_money(order)
        if order.number and _can(request, "payments.view")
        else None,
        "can_pay": _can(request, "payments.manage") and status != OrderStatus.CANCELLED,
        "pdf_name": pdf.file_name(order),
    }
    return render(request, "purchasing/order_detail.html", context)


@permission_required("purchasing.po.view")
def order_pdf(request: HttpRequest, public_id) -> HttpResponse:
    """The order as a PDF, in the order's language. Opens in the browser's PDF viewer
    (where Print is); ?download=1 saves it instead. Never cached: it holds prices."""
    order = _order(request, public_id)
    return _pdf_response(order, download=request.GET.get("download") == "1")


def _pdf_response(order, *, download: bool = False) -> HttpResponse:
    response = HttpResponse(pdf.render(order), content_type="application/pdf")
    how = "attachment" if download else "inline"
    response["Content-Disposition"] = f'{how}; filename="{pdf.file_name(order)}"'
    add_never_cache_headers(response)
    return response


def _back_to_share(order) -> HttpResponse:
    return redirect(f"{reverse('purchasing:order_detail', args=[order.public_id])}#share-h")


@require_POST
@permission_required("purchasing.po.view")
def order_share(request: HttpRequest, public_id) -> HttpResponse:
    order = _order(request, public_id)
    try:
        sharing.make_link(order=order, by=request.user)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    return _back_to_share(order)


@require_POST
@permission_required("purchasing.po.view")
def order_share_off(request: HttpRequest, public_id) -> HttpResponse:
    order = _order(request, public_id)
    if sharing.turn_off(order=order, by=request.user):
        messages.success(request, _("The link is turned off. It no longer opens the PDF."))
    return _back_to_share(order)


@otp_exempt
@require_safe
@ratelimit("shared-pdf", limit=60, window=15 * 60, methods=("GET", "HEAD"))
def shared_pdf(request: HttpRequest, token: str) -> HttpResponse:
    """The supplier opened the link in a WhatsApp message: the PDF, with no sign-in. Search
    engines are told to stay away, and the address isn't passed on to other sites."""
    link = sharing.find_link(token)
    if link is None:
        response = render(request, "purchasing/link_unusable.html", status=404)
    else:
        response = _pdf_response(link.order)
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Referrer-Policy"] = "no-referrer"
    add_never_cache_headers(response)
    return response


def _act(request, order, call, done: str):
    try:
        call()
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, done)
    return redirect("purchasing:order_detail", public_id=order.public_id)


@require_POST
@permission_required("purchasing.po.manage")
def order_send(request: HttpRequest, public_id) -> HttpResponse:
    order = _order(request, public_id)
    try:
        _place(request, order)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    return redirect("purchasing:order_detail", public_id=order.public_id)


@require_POST
@permission_required("purchasing.po.approve")
def order_approve(request: HttpRequest, public_id) -> HttpResponse:
    order = _order(request, public_id)
    return _act(
        request,
        order,
        lambda: orders.approve(order=order, by=request.user),
        _("%(number)s is approved. It can be sent to the supplier now.") % {"number": order.number},
    )


@require_POST
@permission_required("purchasing.po.manage")
def order_delete(request: HttpRequest, public_id) -> HttpResponse:
    order = _order(request, public_id)
    try:
        orders.delete_draft(order=order, by=request.user)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("purchasing:order_detail", public_id=order.public_id)
    messages.success(request, _("The draft order is deleted."))
    return redirect("purchasing:order_list")


REASON_PAGES = {
    # action: (title, label, help, button, required message, done message)
    "send_back": (
        lambda: _("Send back %(number)s"),
        lambda: _("What needs to change?"),
        lambda: _("The person who made the order sees this. The order goes back to Draft."),
        lambda: _("Send back"),
        lambda: _("Say what needs to change"),
        lambda: _("%(number)s is sent back as a draft."),
    ),
    "cancel": (
        lambda: _("Cancel %(number)s"),
        lambda: _("Why is it cancelled?"),
        lambda: _("If the supplier already has the order, tell them it's cancelled."),
        lambda: _("Cancel order"),
        lambda: _("Say why the order is cancelled"),
        lambda: _("%(number)s is cancelled."),
    ),
    "close": (
        lambda: _("Close %(number)s short"),
        lambda: _("Why won't the rest come?"),
        lambda: _(
            "Use this when the rest of the goods will never arrive. What came stays in stock."
        ),
        lambda: _("Close order short"),
        lambda: _("Say why the rest won't come"),
        lambda: _("%(number)s is closed short."),
    ),
}

SERVICES = {
    "send_back": orders.send_back,
    "cancel": orders.cancel,
    "close": orders.close_short,
}


def _reason_page(request, public_id, action: str) -> HttpResponse:
    order = _order(request, public_id)
    title, label, help_text, button, required, done = (text() for text in REASON_PAGES[action])
    number = order.number or _("Draft order")
    form = ReasonForm(
        request.POST or None, label=label, help_text=help_text, required_message=required
    )
    if request.method == "POST" and form.is_valid():
        try:
            SERVICES[action](order=order, by=request.user, reason=form.cleaned_data["reason"])
        except ValidationError as error:
            _add_errors(form, error)
        else:
            messages.success(request, done % {"number": number})
            return redirect("purchasing:order_detail", public_id=order.public_id)
    context = {
        "order": order,
        "form": form,
        "title": title % {"number": number},
        "button": button,
        "danger": action != "send_back",
    }
    return render(request, "purchasing/order_reason.html", context)


@permission_required("purchasing.po.approve")
def order_send_back(request: HttpRequest, public_id) -> HttpResponse:
    return _reason_page(request, public_id, "send_back")


@permission_required("purchasing.po.manage")
def order_cancel(request: HttpRequest, public_id) -> HttpResponse:
    return _reason_page(request, public_id, "cancel")


@permission_required("purchasing.po.manage")
def order_close(request: HttpRequest, public_id) -> HttpResponse:
    return _reason_page(request, public_id, "close")
