from django.urls import path

from . import views

app_name = "core"  # lets templates write {% url "core:home" %}

urlpatterns = [
    path("", views.home, name="home"),
    path("more/", views.more, name="more"),
    path("styleguide/", views.styleguide, name="styleguide"),
    path("styleguide/toast/", views.styleguide_toast, name="styleguide_toast"),
]
