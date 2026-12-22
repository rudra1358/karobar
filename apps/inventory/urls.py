from django.urls import path

from . import catalogue_views as catalogue

app_name = "inventory"

urlpatterns = [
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
