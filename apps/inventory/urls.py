from django.urls import path

from . import catalogue_views as catalogue
from . import import_views as imports
from . import item_views as item
from . import stock_views as stock

app_name = "inventory"

urlpatterns = [
    path("stock/", item.item_list, name="item_list"),
    path("stock/items/new/", item.item_create, name="item_create"),
    path("stock/items.<str:file_type>", item.item_export, name="item_export"),
    path("stock/items/<uuid:public_id>/", item.item_detail, name="item_detail"),
    path("stock/items/<uuid:public_id>/edit/", item.item_edit, name="item_edit"),
    path("stock/items/<uuid:public_id>/archive/", item.item_archive, name="item_archive"),
    path("stock/items/<uuid:public_id>/restore/", item.item_restore, name="item_restore"),
    path("stock/items/<uuid:public_id>/history/", stock.item_history, name="item_history"),
    path("stock/import/", imports.import_start, name="import_start"),
    path("stock/import/template-<str:kind>.xlsx", imports.import_template, name="import_template"),
    path("stock/import/<uuid:public_id>/", imports.import_preview, name="import_preview"),
    path("stock/import/<uuid:public_id>/add/", imports.import_confirm, name="import_confirm"),
    path("stock/import/<uuid:public_id>/cancel/", imports.import_cancel, name="import_cancel"),
    path(
        "stock/import/<uuid:public_id>/rows-to-fix.xlsx",
        imports.import_bad_rows,
        name="import_bad_rows",
    ),
    path("stock/in/", stock.stock_in, name="stock_in"),
    path("stock/out/", stock.stock_out, name="stock_out"),
    path("stock/count/", stock.stock_count, name="stock_count"),
    path("stock/move/", stock.stock_transfer, name="stock_transfer"),
    path("stock/entries/<uuid:public_id>/undo/", stock.movement_undo, name="movement_undo"),
    path("stock/units/", catalogue.unit_list, name="unit_list"),
    path("stock/units/new/", catalogue.unit_create, name="unit_create"),
    path("stock/units/<uuid:public_id>/", catalogue.unit_detail, name="unit_detail"),
    path("stock/units/<uuid:public_id>/archive/", catalogue.unit_archive, name="unit_archive"),
    path("stock/units/<uuid:public_id>/restore/", catalogue.unit_restore, name="unit_restore"),
    path("stock/categories/", catalogue.category_list, name="category_list"),
    path("stock/categories/new/", catalogue.category_create, name="category_create"),
    path("stock/categories/<uuid:public_id>/", catalogue.category_detail, name="category_detail"),
    path(
        "stock/categories/<uuid:public_id>/archive/",
        catalogue.category_archive,
        name="category_archive",
    ),
    path(
        "stock/categories/<uuid:public_id>/restore/",
        catalogue.category_restore,
        name="category_restore",
    ),
    path("settings/locations/", catalogue.location_list, name="location_list"),
    path("settings/locations/new/", catalogue.location_create, name="location_create"),
    path("settings/locations/<uuid:public_id>/", catalogue.location_detail, name="location_detail"),
    path(
        "settings/locations/<uuid:public_id>/archive/",
        catalogue.location_archive,
        name="location_archive",
    ),
    path(
        "settings/locations/<uuid:public_id>/restore/",
        catalogue.location_restore,
        name="location_restore",
    ),
    path("settings/stock-rules/", catalogue.stock_rules, name="stock_rules"),
]
