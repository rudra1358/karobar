"""Pages for suppliers: the list, add, change, archive and restore, and the supplier's page.

Who sees what:
- suppliers.view: the list and the supplier's page.
- suppliers.manage: add, change, archive, restore, import.
- payments.view: the amount due (money owed is not for everyone).
"""

from django.contrib import messages
from django.contrib.postgres.search import TrigramWordSimilarity
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import Collate
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.businesses.decorators import permission_required
from apps.businesses.idempotency import AlreadySaved
from apps.core import whatsapp
from apps.core.search import normalize
from apps.inventory import import_views as imports
from apps.inventory.item_list import COLLATIONS, DEFAULT_COLLATION

from . import services
from .forms import NewSupplierForm, SupplierFilterForm, SupplierForm
from .models import Supplier

PER_PAGE = 50
RECENT_ORDERS = 10


def _can(request, code: str) -> bool:
    return request.membership.has_perm(code)


def _supplier(request, public_id) -> Supplier:
    return get_object_or_404(Supplier.objects.for_business(request.business), public_id=public_id)


def _save_or_errors(form, call):
    """Run a service; put its ValidationError next to the right box."""
    try:
        return call()
    except ValidationError as error:
        if hasattr(error, "error_dict"):
            for field, errors in error.error_dict.items():
                form.add_error(field if field in form.fields else None, errors)
        else:
            form.add_error(None, error)
        return None


def find(business, search: str = "", *, archived: bool = False, language: str = "en"):
    found = Supplier.objects.for_business(business).filter(is_archived=archived)
    words = normalize(search).split()
    for word in words:
        found = found.filter(search_text__contains=word)
    name = Collate("name", COLLATIONS.get(language, DEFAULT_COLLATION))
    if words:
        rank = TrigramWordSimilarity(" ".join(words), "search_text")
        return found.annotate(rank=rank).order_by("-rank", name, "pk")
    return found.order_by(name, "pk")


@permission_required("suppliers.view")
def supplier_list(request: HttpRequest) -> HttpResponse:
    business = request.business
    form = SupplierFilterForm(request.GET or None)
    search, archived = form.values()
    found = find(business, search, archived=archived, language=get_language() or "en")
    show_orders = _can(request, "purchasing.po.view")
    if show_orders:
        found = found.annotate(open_orders=_open_orders())
    if _can(request, "payments.view"):
        from apps.purchasing.payments import with_due  # that app imports this one

        found = with_due(found, business)
    page = Paginator(found, PER_PAGE).get_page(request.GET.get("page"))
    query = request.GET.copy()
    query.pop("page", None)
    context = {
        "form": form,
        "page": page,
        "search": search,
        "archived": archived,
        "query": query.urlencode(),
        "has_suppliers": bool(page.object_list) or Supplier.objects.for_business(business).exists(),
        "can_manage": _can(request, "suppliers.manage"),
        "show_due": _can(request, "payments.view"),
        "show_orders": show_orders,
    }
    return render(request, "suppliers/supplier_list.html", context)


def _open_orders():
    """How many of the supplier's orders are still waiting for goods (or approval)."""
    from apps.purchasing.models import OPEN_STATUSES, OrderStatus

    return Count(
        "orders", filter=Q(orders__status__in=(OrderStatus.PENDING_APPROVAL, *OPEN_STATUSES))
    )


@permission_required("suppliers.manage")
def supplier_create(request: HttpRequest) -> HttpResponse:
    form = NewSupplierForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = {name: form.cleaned_data[name] for name in SupplierForm.Meta.fields}
        try:
            supplier = _save_or_errors(
                form,
                lambda: services.create_supplier(
                    business=request.business,
                    by=request.user,
                    key=form.cleaned_data["form_key"],
                    **data,
                ),
            )
        except AlreadySaved:
            messages.info(request, _("This supplier was already added."))
            return redirect("suppliers:supplier_list")
        if supplier:
            messages.success(request, _("%(name)s is added.") % {"name": supplier.name})
            _warn_state(request, supplier)
            if "add_another" in request.POST:
                return redirect("suppliers:supplier_create")
            return redirect("suppliers:supplier_detail", public_id=supplier.public_id)
    return render(request, "suppliers/supplier_form.html", {"form": form, "supplier": None})


@permission_required("suppliers.manage")
def supplier_edit(request: HttpRequest, public_id) -> HttpResponse:
    supplier = _supplier(request, public_id)
    form = SupplierForm(request.POST or None, instance=supplier)
    if request.method == "POST" and form.is_valid():
        data = {name: form.cleaned_data[name] for name in SupplierForm.Meta.fields}
        saved = _save_or_errors(
            form, lambda: services.update_supplier(supplier=supplier, by=request.user, **data)
        )
        if saved:
            messages.success(request, _("%(name)s is saved.") % {"name": saved.name})
            _warn_state(request, saved)
            return redirect("suppliers:supplier_detail", public_id=saved.public_id)
        supplier.refresh_from_db()  # the failed save may have changed it in memory
    return render(request, "suppliers/supplier_form.html", {"form": form, "supplier": supplier})


def _warn_state(request, supplier: Supplier) -> None:
    if supplier.state_mismatch:
        messages.warning(request, state_warning(supplier))


def state_warning(supplier: Supplier) -> str:
    from apps.gst.states import get_state

    gstin_state = get_state(supplier.gstin_state)
    chosen = get_state(supplier.state)
    return _(
        "The GSTIN is from %(gstin_state)s, but the state chosen is %(chosen)s. GST on "
        "orders follows the state chosen. Check which is right."
    ) % {
        "gstin_state": gstin_state.name if gstin_state else supplier.gstin_state,
        "chosen": chosen.name if chosen else supplier.state,
    }


@require_POST
@permission_required("suppliers.manage")
def supplier_archive(request: HttpRequest, public_id) -> HttpResponse:
    supplier = _supplier(request, public_id)
    services.archive_supplier(supplier=supplier, by=request.user)
    messages.success(
        request,
        _("%(name)s is archived. Their orders and payments are kept, and you can restore them.")
        % {"name": supplier.name},
    )
    return redirect("suppliers:supplier_list")


@require_POST
@permission_required("suppliers.manage")
def supplier_restore(request: HttpRequest, public_id) -> HttpResponse:
    supplier = _supplier(request, public_id)
    services.restore_supplier(supplier=supplier, by=request.user)
    messages.success(
        request, _("%(name)s is back in the suppliers list.") % {"name": supplier.name}
    )
    return redirect("suppliers:supplier_detail", public_id=supplier.public_id)


@permission_required("suppliers.view")
def supplier_detail(request: HttpRequest, public_id) -> HttpResponse:
    from apps.purchasing.payments import supplier_money  # that app imports this one
    from apps.purchasing.receive_views import recent_receipts

    supplier = _supplier(request, public_id)
    number = supplier.whatsapp_number
    show_orders = _can(request, "purchasing.po.view")
    recent = []
    if show_orders:
        recent = list(supplier.orders.order_by("-order_date", "-created_at")[:RECENT_ORDERS])
    return render(
        request,
        "suppliers/supplier_detail.html",
        {
            "supplier": supplier,
            "money": supplier_money(supplier) if _can(request, "payments.view") else None,
            "can_pay": _can(request, "payments.manage"),
            "can_manage": _can(request, "suppliers.manage"),
            "show_due": _can(request, "payments.view"),
            "chat_link": whatsapp.chat_link(number) if number else "",
            "state_warning": state_warning(supplier) if supplier.state_mismatch else "",
            "show_orders": show_orders,
            "recent_orders": recent,
            "received": recent_receipts(request, supplier=supplier),
            "recent_limit": RECENT_ORDERS,
            "can_order": _can(request, "purchasing.po.manage") and not supplier.is_archived,
        },
    )


# --- Import from Excel (the pages are shared with stock: apps/inventory/import_views.py) ---


@permission_required("suppliers.manage")
def import_start(request: HttpRequest) -> HttpResponse:
    return imports.start(request, imports.SUPPLIERS)


@permission_required("suppliers.manage")
def import_template(request: HttpRequest, kind: str) -> HttpResponse:
    return imports.template(request, imports.SUPPLIERS, kind)


@permission_required("suppliers.manage")
def import_preview(request: HttpRequest, public_id) -> HttpResponse:
    return imports.preview(request, imports.SUPPLIERS, public_id)


@require_POST
@permission_required("suppliers.manage")
def import_confirm(request: HttpRequest, public_id) -> HttpResponse:
    return imports.confirm(request, imports.SUPPLIERS, public_id)


@require_POST
@permission_required("suppliers.manage")
def import_cancel(request: HttpRequest, public_id) -> HttpResponse:
    return imports.cancel(request, imports.SUPPLIERS, public_id)


@permission_required("suppliers.manage")
def import_bad_rows(request: HttpRequest, public_id) -> HttpResponse:
    return imports.bad_rows(request, imports.SUPPLIERS, public_id)
