"""The "Order what is low" page: tick items, check the quantities, get draft orders."""

from dataclasses import dataclass
from decimal import Decimal

from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.utils.translation import get_language, gettext, ngettext
from django.utils.translation import gettext_lazy as _

from apps.businesses.decorators import permission_required
from apps.businesses.idempotency import AlreadySaved, OnceForm
from apps.core.formatting import format_quantity
from apps.core.forms import NumberField, number_errors, number_input
from apps.suppliers.models import Supplier

from . import orders, reorder
from .views import _add_errors, _line_errors


class ReorderLineForm(forms.Form):
    """One low item. Its boxes count only when it's ticked."""

    pick = forms.BooleanField(required=False, widget=forms.CheckboxInput())
    quantity = NumberField(
        label=_("Quantity"),
        required=False,
        max_digits=14,
        decimal_places=3,
        min_value=Decimal(0),
        widget=number_input(),
        error_messages=number_errors(3),
    )
    supplier = forms.ModelChoiceField(
        label=_("Supplier"),
        queryset=Supplier.objects.none(),
        required=False,
        to_field_name="public_id",
        empty_label=_("Choose a supplier"),
        widget=forms.Select(attrs={"class": "select"}),
        error_messages={"invalid_choice": _("Choose a supplier from the list")},
    )

    def __init__(self, *args, candidate: reorder.Candidate, suppliers, **kwargs):
        super().__init__(*args, **kwargs)
        self.candidate = candidate
        item = candidate.item
        self.fields["pick"].label = item.name
        self.fields["quantity"].label = gettext("Quantity (%(unit)s)") % {"unit": item.unit.short}
        if not item.unit.allows_decimal:
            self.fields["quantity"].widget.attrs["inputmode"] = "numeric"
        for name in ("quantity", "supplier"):
            self.fields[name].hide_optional = True
        if candidate.supplier is not None:
            del self.fields["supplier"]  # the usual one; it can be changed on the draft
        else:
            self.fields["supplier"].queryset = suppliers

    def clean(self):
        data = super().clean()
        if not data.get("pick"):
            self.errors.clear()  # not ticked: whatever is in the boxes doesn't matter
            return data
        quantity = data.get("quantity")
        if "quantity" not in self.errors:
            if not quantity:
                self.add_error("quantity", gettext("Enter the quantity"))
            elif (
                not self.candidate.item.unit.allows_decimal
                and quantity != quantity.to_integral_value()
            ):
                self.add_error(
                    "quantity",
                    gettext("%(unit)s are counted in whole numbers. Enter a number like 3.")
                    % {"unit": self.candidate.item.unit.label},
                )
        if "supplier" in self.fields and "supplier" not in self.errors and not data["supplier"]:
            self.add_error("supplier", gettext("Choose a supplier"))
        return data

    def choice(self) -> reorder.Choice:
        supplier = self.candidate.supplier or self.cleaned_data["supplier"]
        return reorder.Choice(self.candidate.item, self.cleaned_data["quantity"], supplier)


@dataclass
class Row:
    form: ReorderLineForm
    candidate: reorder.Candidate
    error: str = ""

    @property
    def prefix(self) -> str:
        return self.form.prefix


def _rows(request, found: list[reorder.Candidate]) -> list[Row]:
    suppliers = Supplier.objects.for_business(request.business).filter(is_archived=False)
    suppliers = suppliers.order_by("name")
    rows = []
    for each in found:
        suggested = format_quantity(each.suggested).replace(",", "") if each.suggested else ""
        form = ReorderLineForm(
            request.POST or None,
            prefix=f"l-{each.item.public_id.hex}",
            candidate=each,
            suppliers=suppliers,
            initial={
                # Ticked when there is nothing left to decide.
                "pick": bool(each.supplier and each.suggested and not each.enough_coming),
                "quantity": suggested,
            },
        )
        rows.append(Row(form, each))
    return rows


@permission_required("purchasing.po.manage")
def reorder_page(request: HttpRequest) -> HttpResponse:
    business = request.business
    found = reorder.candidates(business, language=get_language() or "en")
    rows = _rows(request, found)
    form = OnceForm(request.POST or None)
    if request.method == "POST" and all([form.is_valid(), *[row.form.is_valid() for row in rows]]):
        chosen = [row for row in rows if row.form.cleaned_data.get("pick")]
        try:
            made = reorder.create_drafts(
                business=business,
                by=request.user,
                choices=[row.form.choice() for row in chosen],
                key=form.cleaned_data["form_key"],
            )
        except AlreadySaved:
            messages.info(request, gettext("These orders were already made."))
            return redirect("purchasing:order_list")
        except orders.LineProblem as problem:
            form.add_error(None, problem.message)
        except ValidationError as error:
            _add_errors(form, error)
        else:
            messages.success(
                request,
                ngettext(
                    "%(count)s draft order is made. Check it, then send it.",
                    "%(count)s draft orders are made. Check each one, then send it.",
                    len(made),
                )
                % {"count": len(made)},
            )
            if len(made) == 1:
                return redirect("purchasing:order_detail", public_id=made[0].public_id)
            response = redirect("purchasing:order_list")
            response["Location"] += "?show=draft"
            return response
    context = {
        "form": form,
        "rows": rows,
        "line_errors": _line_errors(rows),
        "limit": reorder.LIMIT,
        "has_suppliers": Supplier.objects.for_business(business).filter(is_archived=False).exists(),
    }
    return render(request, "purchasing/reorder.html", context)
