from django.urls import path

from . import views

app_name = "suppliers"

urlpatterns = [
    path("suppliers/", views.supplier_list, name="supplier_list"),
    path("suppliers/new/", views.supplier_create, name="supplier_create"),
    path("suppliers/<uuid:public_id>/", views.supplier_detail, name="supplier_detail"),
    path("suppliers/<uuid:public_id>/edit/", views.supplier_edit, name="supplier_edit"),
    path("suppliers/<uuid:public_id>/archive/", views.supplier_archive, name="supplier_archive"),
    path("suppliers/<uuid:public_id>/restore/", views.supplier_restore, name="supplier_restore"),
]

urlpatterns += [
    path("suppliers/import/", views.import_start, name="import_start"),
    path(
        "suppliers/import/template-<str:kind>.xlsx", views.import_template, name="import_template"
    ),
    path("suppliers/import/<uuid:public_id>/", views.import_preview, name="import_preview"),
    path("suppliers/import/<uuid:public_id>/add/", views.import_confirm, name="import_confirm"),
    path("suppliers/import/<uuid:public_id>/cancel/", views.import_cancel, name="import_cancel"),
    path(
        "suppliers/import/<uuid:public_id>/rows-to-fix.xlsx",
        views.import_bad_rows,
        name="import_bad_rows",
    ),
]
