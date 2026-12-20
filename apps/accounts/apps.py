from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """People who log in: the custom User model. Login pages and invites come in Phase 2."""

    name = "apps.accounts"
    label = "accounts"
    verbose_name = "Accounts"
