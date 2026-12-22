"""GST rates as data, not code (brief Section 7, D-018).

The rate list changes when the GST Council changes it: GST 2.0 (22 September 2025)
moved most goods to 0%, 5%, 18% and 40%, and the old 12% and 28% slabs were largely
removed. Keeping the list in a table means a change is a data update, not a release.

Rates are shared by every business (this is not a tenant model). A rate is never
deleted: old items and purchase orders may point to it. A rate that no longer applies
is marked inactive, so forms stop offering it while old records still show it.
"""

from decimal import Decimal

from django.db import models
from django.utils.translation import gettext_lazy as _


class GstRateQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)


class GstRate(models.Model):
    rate = models.DecimalField(_("GST rate"), max_digits=5, decimal_places=2, unique=True)
    is_active = models.BooleanField(default=True)

    objects = GstRateQuerySet.as_manager()

    class Meta:
        ordering = ["rate"]
        verbose_name = _("GST rate")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rate__gte=0, rate__lte=100), name="gstrate_between_0_and_100"
            )
        ]

    def __str__(self) -> str:
        return self.label

    @property
    def label(self) -> str:
        """ "18%", "0.25%", "0%": no trailing zeros."""
        return f"{format_rate(self.rate)}%"


def format_rate(rate: Decimal) -> str:
    text = f"{rate:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text
