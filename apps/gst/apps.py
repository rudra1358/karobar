from django.apps import AppConfig


class GstConfig(AppConfig):
    """All GST rules in one place (D-005): states, GSTIN checks, and from Phase 4 tax maths."""

    name = "apps.gst"
    label = "gst"
    verbose_name = "GST"
