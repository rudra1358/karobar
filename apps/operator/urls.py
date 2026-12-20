from django.urls import path

from . import views

app_name = "operator"

urlpatterns = [
    path("", views.business_list, name="business_list"),
    path("businesses/new/", views.business_create, name="business_create"),
    path("businesses/<uuid:public_id>/", views.business_detail, name="business_detail"),
    path("businesses/<uuid:public_id>/status/", views.business_status, name="business_status"),
    path("businesses/<uuid:public_id>/limit/", views.business_limit, name="business_limit"),
    path("businesses/<uuid:public_id>/owner-invite/", views.owner_invite, name="owner_invite"),
]
