"""Pages for importing items or opening stock: upload, preview, confirm (D-042).

The work happens in apps/inventory/importing.py; these views only move between pages.
Importing items needs items.manage; opening stock also needs stock.adjust.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.businesses.decorators import permission_required

from . import importing
from .forms import ImportForm
from .models import ImportJob

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PREVIEW_ROWS = 200  # rows shown on the preview page; the counts cover every row


def _allow_stock(request) -> bool:
    return request.membership.has_perm("stock.adjust")


def _job(request, public_id) -> ImportJob:
    job = get_object_or_404(ImportJob.objects.for_business(request.business), public_id=public_id)
    if job.kind == ImportJob.Kind.OPENING_STOCK and not _allow_stock(request):
        raise PermissionDenied
    return job


def _file(content: bytes, name: str) -> HttpResponse:
    response = HttpResponse(content, content_type=XLSX)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


@permission_required("items.manage")
def import_start(request: HttpRequest) -> HttpResponse:
    allow_stock = _allow_stock(request)
    form = ImportForm(request.POST or None, request.FILES or None, allow_stock=allow_stock)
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
            return redirect("inventory:import_preview", public_id=job.public_id)
    return render(
        request, "inventory/import_start.html", {"form": form, "allow_stock": allow_stock}
    )


@permission_required("items.manage")
def import_template(request: HttpRequest, kind: str) -> HttpResponse:
    if kind not in ImportJob.Kind.values:
        raise Http404
    if kind == ImportJob.Kind.OPENING_STOCK and not _allow_stock(request):
        raise PermissionDenied
    name = "items-template.xlsx" if kind == ImportJob.Kind.ITEMS else "opening-stock-template.xlsx"
    return _file(importing.template(request.business, kind), name)


@permission_required("items.manage")
def import_preview(request: HttpRequest, public_id) -> HttpResponse:
    job = _job(request, public_id)
    good, bad = importing.preview_rows(job)
    return render(
        request,
        "inventory/import_preview.html",
        {
            "job": job,
            "bad": bad[:PREVIEW_ROWS],
            "good": good[:PREVIEW_ROWS],
            "more_bad": len(bad) > PREVIEW_ROWS,
            "more_good": len(good) > PREVIEW_ROWS,
            "ignored": job.data.get("ignored", []),
            "new_categories": job.data.get("new_categories", []),
        },
    )


@require_POST
@permission_required("items.manage")
def import_confirm(request: HttpRequest, public_id) -> HttpResponse:
    job = _job(request, public_id)
    if job.status == ImportJob.Status.PREVIEW and job.good_count == 0:
        messages.error(request, _("No row can be added. Fix the file and upload it again."))
        return redirect("inventory:import_preview", public_id=job.public_id)
    job = importing.confirm(business=request.business, by=request.user, job=job)
    return redirect("inventory:import_preview", public_id=job.public_id)


@require_POST
@permission_required("items.manage")
def import_cancel(request: HttpRequest, public_id) -> HttpResponse:
    job = _job(request, public_id)
    importing.cancel(business=request.business, by=request.user, job=job)
    messages.info(request, _("The import is cancelled. Nothing was added."))
    return redirect("inventory:import_start")


@permission_required("items.manage")
def import_bad_rows(request: HttpRequest, public_id) -> HttpResponse:
    job = _job(request, public_id)
    return _file(importing.bad_rows(job), "rows-to-fix.xlsx")
