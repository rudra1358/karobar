"""Pages for money: what is owed to each supplier, the payments, record one, undo one, and a
supplier's account line by line.

- payments.view: see dues and payments.
- payments.manage: record and undo payments. The app only writes down what was paid; it
  never moves money.
"""

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

from apps.businesses.decorators import permission_required
from apps.businesses.idempotency import AlreadySaved, OnceForm
from apps.businesses.numbering import business_today
from apps.core.forms import NumberField, number_errors, number_input
from apps.suppliers.models import Supplier

from . import payments
from .forms import ReasonForm
from .models import PaymentMode, PurchaseOrder, SupplierPayment
from .views import _add_errors, _by_id, _can, _pick_supplier

PER_PAGE = 50
RECENT = 10


class PaymentForm(OnceForm):
    amount = NumberField(
        label=_("Amount paid"),
        max_digits=14,
        decimal_places=2,
        widget=number_input("input--short"),
        error_messages={**number_errors(2), "required": _("Enter the amount")},
    )
    paid_date = forms.DateField(
        label=_("Date paid"),
        widget=forms.DateInput(attrs={"class": "input input--short", "type": "date"}),
        error_messages={
            "invalid": _("Enter a date, like 31/12/2026"),
            "required": _("Enter the date it was paid"),
        },
    )
    mode = forms.ChoiceField(
        label=_("How was it paid?"),
        choices=PaymentMode.choices,
        widget=forms.RadioSelect,
        error_messages={"required": _("Choose how it was paid")},
    )
    order = forms.ModelChoiceField(
        label=_("For which order?"),
        queryset=PurchaseOrder.objects.none(),
        required=False,
        to_field_name="public_id",
        empty_label=_("Not for one order"),
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={"invalid_choice": _("Choose an order from the list")},
    )
    reference = forms.CharField(
        label=_("Reference"),
        required=False,
        max_length=80,
        help_text=_("UPI or bank reference, or the cheque number."),
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
    )
    note = forms.CharField(
        label=_("Note"),
        required=False,
        max_length=500,
        widget=forms.TextInput(attrs={"class": "input", "autocomplete": "off"}),
    )

    def __init__(self, *args, supplier: Supplier, **kwargs):
        super().__init__(*args, **kwargs)
        orders = payments.payable_orders(supplier)
        if orders.exists():
            self.fields["order"].queryset = orders
        else:
            del self.fields["order"]
        if not self.is_bound:
            self.initial.setdefault("paid_date", business_today(supplier.business))


class PaymentFilterForm(forms.Form):
    q = forms.CharField(
        label=_("Search payments"),
        required=False,
        max_length=100,
        help_text=_("Supplier, order number or reference"),
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "type": "search",
                "autocomplete": "off",
                "enterkeyhint": "search",
            }
        ),
    )

    def value(self) -> str:
        return self.cleaned_data["q"].strip() if self.is_bound and self.is_valid() else ""


def _payments(request):
    return SupplierPayment.objects.for_business(request.business).select_related(
        "supplier", "order"
    )


def _payment(request, public_id) -> SupplierPayment:
    return get_object_or_404(_payments(request), public_id=public_id)


@permission_required("payments.view")
def dues(request: HttpRequest) -> HttpResponse:
    """Who is owed how much, the largest first."""
    business = request.business
    owed = payments.with_due(Supplier.objects.for_business(business), business)
    page = Paginator(owed.filter(due__gt=0).order_by("-due", "name", "pk"), PER_PAGE).get_page(
        request.GET.get("page")
    )
    context = {
        "page": page,
        "advances": list(owed.filter(due__lt=0).order_by("due", "name", "pk")[:PER_PAGE]),
        "no_amount": sum(owed.filter(no_amount__gt=0).values_list("no_amount", flat=True)),
        "totals": payments.totals(business),
        "recent": list(_payments(request).order_by("-paid_date", "-pk")[:RECENT]),
        "can_pay": _can(request, "payments.manage"),
    }
    return render(request, "purchasing/dues.html", context)


@permission_required("payments.view")
def payment_list(request: HttpRequest) -> HttpResponse:
    form = PaymentFilterForm(request.GET or None)
    search = form.value()
    supplier = _by_id(Supplier.objects.for_business(request.business), request.GET.get("supplier"))
    found = _payments(request)
    if supplier is not None:
        found = found.filter(supplier=supplier)
    for word in search.split():
        found = found.filter(
            Q(supplier__search_text__icontains=word)
            | Q(order__number__icontains=word)
            | Q(reference__icontains=word)
        )
    page = Paginator(found.order_by("-paid_date", "-pk"), PER_PAGE).get_page(
        request.GET.get("page")
    )
    query = request.GET.copy()
    query.pop("page", None)
    context = {
        "form": form,
        "page": page,
        "supplier": supplier,
        "filtered": bool(search or supplier),
        "has_payments": bool(page.object_list) or _payments(request).exists(),
        "query": query.urlencode(),
        "can_pay": _can(request, "payments.manage"),
    }
    return render(request, "purchasing/payment_list.html", context)


@permission_required("payments.manage")
def payment_new(request: HttpRequest) -> HttpResponse:
    """Whom did you pay (?supplier= or ?order=), then how much and how."""
    business = request.business
    order = None
    if request.GET.get("order"):
        order = _by_id(
            PurchaseOrder.objects.for_business(business).select_related("supplier"),
            request.GET["order"],
        )
        if order is None:
            raise Http404
        supplier = order.supplier
    elif request.GET.get("supplier"):
        supplier = _by_id(Supplier.objects.for_business(business), request.GET["supplier"])
        if supplier is None:
            raise Http404
    else:
        return _pick_supplier(request, purpose="pay")
    form = PaymentForm(
        request.POST or None,
        supplier=supplier,
        initial={"order": order.public_id if order is not None else None},
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            payment = payments.record_payment(
                business=business,
                by=request.user,
                supplier=supplier,
                order=data.get("order"),
                amount=data["amount"],
                mode=data["mode"],
                paid_date=data["paid_date"],
                reference=data["reference"],
                note=data["note"],
                key=data["form_key"],
            )
        except AlreadySaved:
            messages.info(request, gettext("This was already saved."))
            return redirect("purchasing:payment_list")
        except ValidationError as error:
            _add_errors(form, error)
        else:
            messages.success(request, gettext("The payment is recorded."))
            return redirect("purchasing:payment_detail", public_id=payment.public_id)
    context = {
        "form": form,
        "supplier": payments.supplier_money(supplier),
        "order": order,
        "order_money": payments.order_money(order) if order is not None else None,
    }
    return render(request, "purchasing/payment_new.html", context)


@permission_required("payments.view")
def payment_detail(request: HttpRequest, public_id) -> HttpResponse:
    payment = _payment(request, public_id)
    context = {
        "payment": payment,
        "supplier": payments.supplier_money(payment.supplier),
        "can_undo": _can(request, "payments.manage") and not payment.is_undone,
        "can_open_order": _can(request, "purchasing.po.view"),
        "zone": request.business.timezone,
    }
    return render(request, "purchasing/payment_detail.html", context)


@permission_required("payments.manage")
def payment_undo(request: HttpRequest, public_id) -> HttpResponse:
    payment = _payment(request, public_id)
    if payment.is_undone:
        messages.info(request, gettext("This payment has already been undone."))
        return redirect("purchasing:payment_detail", public_id=payment.public_id)
    form = ReasonForm(
        request.POST or None,
        label=gettext("Why undo it?"),
        help_text=gettext("For example: typed 50,000 instead of 5,000."),
        required_message=gettext("Say why the payment is undone"),
    )
    if request.method == "POST" and form.is_valid():
        try:
            payments.undo_payment(
                payment=payment, by=request.user, reason=form.cleaned_data["reason"]
            )
        except ValidationError as error:
            _add_errors(form, error)
        else:
            messages.success(request, gettext("The payment is undone. It no longer counts."))
            return redirect("purchasing:payment_detail", public_id=payment.public_id)
    return render(request, "purchasing/payment_undo.html", {"payment": payment, "form": form})


@permission_required("payments.view")
def supplier_account(request: HttpRequest, public_id) -> HttpResponse:
    supplier = get_object_or_404(
        Supplier.objects.for_business(request.business), public_id=public_id
    )
    context = {
        "supplier": payments.supplier_money(supplier),
        "page": Paginator(payments.ledger(supplier), PER_PAGE).get_page(request.GET.get("page")),
        "can_pay": _can(request, "payments.manage"),
        "can_open_receipts": _can(request, "purchasing.receive")
        or _can(request, "purchasing.po.view"),
    }
    return render(request, "purchasing/supplier_account.html", context)
