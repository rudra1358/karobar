from django.apps import AppConfig


class CoreConfig(AppConfig):
    """Shared building blocks: layout, design system, formatting, middleware, error pages."""

    name = "apps.core"
    label = "core"  # short name Django uses in table names and migrations
    verbose_name = "Core"
