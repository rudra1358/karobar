from django.urls import path

from . import views

app_name = "purchasing"

urlpatterns = [
    path("orders/", views.order_list, name="order_list"),
    path("orders/new/", views.order_create, name="order_create"),
    path("orders/items/", views.order_items, name="order_items"),
    path("orders/totals/", views.order_totals, name="order_totals"),
    path("orders/<uuid:public_id>/", views.order_detail, name="order_detail"),
    path("orders/<uuid:public_id>/pdf/", views.order_pdf, name="order_pdf"),
    path("orders/<uuid:public_id>/share/", views.order_share, name="order_share"),
    path("orders/<uuid:public_id>/share/off/", views.order_share_off, name="order_share_off"),
    path("orders/<uuid:public_id>/edit/", views.order_edit, name="order_edit"),
    path("orders/<uuid:public_id>/send/", views.order_send, name="order_send"),
    path("orders/<uuid:public_id>/approve/", views.order_approve, name="order_approve"),
    path("orders/<uuid:public_id>/send-back/", views.order_send_back, name="order_send_back"),
    path("orders/<uuid:public_id>/cancel/", views.order_cancel, name="order_cancel"),
    path("orders/<uuid:public_id>/close/", views.order_close, name="order_close"),
    path("orders/<uuid:public_id>/delete/", views.order_delete, name="order_delete"),
    # Short, because it goes into a WhatsApp message. No sign-in: the token is the proof.
    path("p/<str:token>/", views.shared_pdf, name="shared_pdf"),
]
