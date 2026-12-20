from django.apps import AppConfig


class CoreConfig(AppConfig):
    """Shared building blocks: layout, design system, formatting, middleware, error pages."""

    name = "apps.core"
    label = "core"  # short name Django uses in table names and migrations
    verbose_name = "Core"

    def ready(self) -> None:
        # ready() runs once, after every app is loaded: the place to connect signals.
        # This one is plumbing for log lines, not business logic (CLAUDE.md).
        from django.core.signals import request_finished

        from .request_id import clear_request_id

        request_finished.connect(clear_request_id, dispatch_uid="core.clear_request_id")
