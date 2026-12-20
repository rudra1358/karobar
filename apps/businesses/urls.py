from django.urls import path

from . import views

app_name = "businesses"

urlpatterns = [
    path("business/switch/", views.switch_business, name="switch"),
    path("activity/", views.activity, name="activity"),
    path("invite/<str:token>/", views.invite, name="invite"),
    path("setup/", views.setup_wizard, name="setup"),
    path("setup/hide/", views.setup_hide, name="setup_hide"),
]
