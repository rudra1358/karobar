"""Pages for importing from Excel or CSV: upload, preview, confirm (D-042, D-047).

The work happens in apps/inventory/importing.py; these views only move between pages.
The same pages serve two places, each with its own URLs and permission:
- Stock (/stock/import/): items (items.manage) and opening stock (also stock.adjust).
- Suppliers (/suppliers/import/, apps/suppliers/urls.py): suppliers (suppliers.manage).
A job from one place is 404 in the other, so each URL's permission covers its jobs.
"""

from dataclasses import dataclass

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_POST

from apps.businesses.decorators import permission_required

from . import importing
from .forms import ImportForm
from .models import ImportJob

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PREVIEW_ROWS = 200  # rows shown on the preview page; the counts cover every row
Kind = ImportJob.Kind


@dataclass(frozen=True)
class Place:
    namespace: str
    kinds: tuple[str, ...]
    back: str  # URL name of the list these imports add to
    back_label: object
    done_label: object
    intro: object


STOCK = Place(
    "inventory",
    (Kind.ITEMS, Kind.OPENING_STOCK),
    "inventory:item_list",
    gettext_lazy("Items"),
    gettext_lazy("Go to items"),
    gettext_lazy(
        "Add many items at once from an Excel or CSV file. You check every row before "
        "anything is added."
    ),
)
SUPPLIERS = Place(
    "suppliers",
    (Kind.SUPPLIERS,),
    "suppliers:supplier_list",
    gettext_lazy("Suppliers"),
    gettext_lazy("Go to suppliers"),
    gettext_lazy(
        "Add many suppliers at once from an Excel or CSV file. You check every row before "
        "anything is added."
    ),
)

CHOICE_LABELS = {
    Kind.ITEMS: gettext_lazy("New items (with how many are in stock, if you like)"),
    Kind.OPENING_STOCK: gettext_lazy("Opening stock for items already in the list"),
    Kind.SUPPLIERS: gettext_lazy("Suppliers"),
}
TEMPLATE_LABELS = {
    Kind.ITEMS: gettext_lazy("Template for new items"),
    Kind.OPENING_STOCK: gettext_lazy("Template for opening stock"),
    Kind.SUPPLIERS: gettext_lazy("Template for suppliers"),
}
TEMPLATE_FILES = {
    Kind.ITEMS: "items-template.xlsx",
    Kind.OPENING_STOCK: "opening-stock-template.xlsx",
    Kind.SUPPLIERS: "suppliers-template.xlsx",
}
EXTRA_PERMISSION = {Kind.OPENING_STOCK: "stock.adjust"}


def _allowed(request, place: Place) -> list[str]:
    """The kinds this person may import here. The view's decorator checked the main
    permission; some kinds need one more."""
    return [
        kind
        for kind in place.kinds
        if kind not in EXTRA_PERMISSION or request.membership.has_perm(EXTRA_PERMISSION[kind])
    ]


def _job(request, place: Place, public_id) -> ImportJob:
    found = ImportJob.objects.for_business(request.business).filter(kind__in=place.kinds)
    job = get_object_or_404(found, public_id=public_id)
    if job.kind not in _allowed(request, place):
        raise PermissionDenied
    return job


def _file(content: bytes, name: str) -> HttpResponse:
    response = HttpResponse(content, content_type=XLSX)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


def _url(place: Place, name: str, *args) -> str:
    return reverse(f"{place.namespace}:{name}", args=args)


def start(request: HttpRequest, place: Place) -> HttpResponse:
    allowed = _allowed(request, place)
    choices = [(kind, CHOICE_LABELS[kind]) for kind in allowed]
    form = ImportForm(request.POST or None, request.FILES or None, choices=choices)
    if request.method == "POST" and form.is_valid():
        try:
            job = importing.create_job(
                business=request.business,
                by=request.user,
                kind=form.cleaned_data["kind"],
                upload=form.cleaned_data["file"],
            )
        except importing.FileProblem as problem:
            form.add_error("file", problem.message)
        else:
            return redirect(_url(place, "import_preview", job.public_id))
    return render(
        request,
        "inventory/import_start.html",
        {
            "form": form,
            "place": place,
            "back_url": reverse(place.back),
            "templates": [
                (TEMPLATE_LABELS[kind], _url(place, "import_template", kind)) for kind in allowed
            ],
        },
    )


def template(request: HttpRequest, place: Place, kind: str) -> HttpResponse:
    if kind not in place.kinds:
        raise Http404
    if kind not in _allowed(request, place):
        raise PermissionDenied
    return _file(importing.template(request.business, kind), TEMPLATE_FILES[kind])


def preview(request: HttpRequest, place: Place, public_id) -> HttpResponse:
    job = _job(request, place, public_id)
    good, bad = importing.preview_rows(job)
    return render(
        request,
        "inventory/import_preview.html",
        {
            "job": job,
            "place": place,
            "back_url": reverse(place.back),
            "start_url": _url(place, "import_start"),
            "confirm_url": _url(place, "import_confirm", job.public_id),
            "cancel_url": _url(place, "import_cancel", job.public_id),
            "bad_rows_url": _url(place, "import_bad_rows", job.public_id),
            "bad": bad[:PREVIEW_ROWS],
            "good": good[:PREVIEW_ROWS],
            "more_bad": len(bad) > PREVIEW_ROWS,
            "more_good": len(good) > PREVIEW_ROWS,
            "ignored": job.data.get("ignored", []),
            "new_categories": job.data.get("new_categories", []),
        },
    )


def confirm(request: HttpRequest, place: Place, public_id) -> HttpResponse:
    job = _job(request, place, public_id)
    if job.status == ImportJob.Status.PREVIEW and job.good_count == 0:
        messages.error(request, _("No row can be added. Fix the file and upload it again."))
        return redirect(_url(place, "import_preview", job.public_id))
    job = importing.confirm(business=request.business, by=request.user, job=job)
    return redirect(_url(place, "import_preview", job.public_id))


def cancel(request: HttpRequest, place: Place, public_id) -> HttpResponse:
    job = _job(request, place, public_id)
    importing.cancel(business=request.business, by=request.user, job=job)
    messages.info(request, _("The import is cancelled. Nothing was added."))
    return redirect(_url(place, "import_start"))


def bad_rows(request: HttpRequest, place: Place, public_id) -> HttpResponse:
    job = _job(request, place, public_id)
    return _file(importing.bad_rows(job), "rows-to-fix.xlsx")


# --- Stock's import pages -------------------------------------------------------------------


@permission_required("items.manage")
def import_start(request: HttpRequest) -> HttpResponse:
    return start(request, STOCK)


@permission_required("items.manage")
def import_template(request: HttpRequest, kind: str) -> HttpResponse:
    return template(request, STOCK, kind)


@permission_required("items.manage")
def import_preview(request: HttpRequest, public_id) -> HttpResponse:
    return preview(request, STOCK, public_id)


@require_POST
@permission_required("items.manage")
def import_confirm(request: HttpRequest, public_id) -> HttpResponse:
    return confirm(request, STOCK, public_id)


@require_POST
@permission_required("items.manage")
def import_cancel(request: HttpRequest, public_id) -> HttpResponse:
    return cancel(request, STOCK, public_id)


@permission_required("items.manage")
def import_bad_rows(request: HttpRequest, public_id) -> HttpResponse:
    return bad_rows(request, STOCK, public_id)
