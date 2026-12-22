from django.apps import AppConfig


class InventoryConfig(AppConfig):
    """Items, units, categories, locations, and stock: levels and the movement ledger."""

    name = "apps.inventory"
    label = "inventory"
    verbose_name = "Inventory"
