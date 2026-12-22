from django.apps import AppConfig


class PurchasingConfig(AppConfig):
    """Purchase orders, goods received, supplier payments (brief 8.5)."""

    name = "apps.purchasing"
    label = "purchasing"
    verbose_name = "Purchasing"
