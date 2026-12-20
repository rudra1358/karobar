from django.apps import AppConfig


class BusinessesConfig(AppConfig):
    """Businesses (the tenants), roles, memberships, invites and the activity log."""

    name = "apps.businesses"
    label = "businesses"
    verbose_name = "Businesses"
