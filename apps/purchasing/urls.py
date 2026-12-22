from django.urls import path

from . import payment_views, receive_views, reorder_views, views

app_name = "purchasing"

urlpatterns = [
    path("orders/", views.order_list, name="order_list"),
    path("orders/new/", views.order_create, name="order_create"),
    path("orders/reorder/", reorder_views.reorder_page, name="reorder"),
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
    path("receive/", receive_views.receive_home, name="receive_home"),
    path("receive/new/", receive_views.receive_new, name="receive_new"),
    path("receive/items/", receive_views.receive_items, name="receive_items"),
    path("receive/<uuid:public_id>/", receive_views.receive_order, name="receive_order"),
    path("receipts/", receive_views.receipt_list, name="receipt_list"),
    path("receipts/<uuid:public_id>/", receive_views.receipt_detail, name="receipt_detail"),
    path("receipts/<uuid:public_id>/bill/", receive_views.receipt_bill, name="receipt_bill"),
    path("receipts/<uuid:public_id>/photo/", receive_views.receipt_photo, name="receipt_photo"),
    path("receipts/<uuid:public_id>/undo/", receive_views.receipt_undo, name="receipt_undo"),
    path("payments/", payment_views.dues, name="dues"),
    path("payments/all/", payment_views.payment_list, name="payment_list"),
    path("payments/new/", payment_views.payment_new, name="payment_new"),
    path("payments/<uuid:public_id>/", payment_views.payment_detail, name="payment_detail"),
    path("payments/<uuid:public_id>/undo/", payment_views.payment_undo, name="payment_undo"),
    path(
        "payments/account/<uuid:public_id>/",
        payment_views.supplier_account,
        name="supplier_account",
    ),
    # Short, because it goes into a WhatsApp message. No sign-in: the token is the proof.
    path("p/<str:token>/", views.shared_pdf, name="shared_pdf"),
]
