from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("sign-in/", views.SignInView.as_view(), name="login"),
    path("sign-out/", views.SignOutView.as_view(), name="logout"),
    path("sign-in/code/", views.verify, name="verify"),
    path("account/two-factor/", views.two_factor_setup, name="two_factor"),
    path("sign-in/forgot/", views.ForgotPasswordView.as_view(), name="forgot_password"),
    path(
        "sign-in/new-password/<uidb64>/<token>/",
        views.NewPasswordView.as_view(),
        name="new_password",
    ),
]
