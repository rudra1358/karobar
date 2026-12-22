from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.gst.hsn import clean_hsn
from apps.gst.models import GstRate

pytestmark = pytest.mark.django_db


def test_the_seeded_rates_follow_gst_2():
    active = [rate.label for rate in GstRate.objects.active()]
    assert active == ["0%", "0.1%", "0.25%", "1.5%", "3%", "5%", "18%", "40%"]
    # The old slabs stay for old records, but forms don't offer them.
    old = GstRate.objects.filter(is_active=False).values_list("rate", flat=True)
    assert sorted(old) == [Decimal("12.00"), Decimal("28.00")]


@pytest.mark.parametrize(
    ("typed", "clean"),
    [
        ("", ""),
        ("8471", "8471"),
        ("8471 30", "847130"),
        ("8471.30.10", "84713010"),
        (" 3917-21 ", "391721"),
    ],
)
def test_hsn_codes_are_cleaned(typed, clean):
    assert clean_hsn(typed) == clean


@pytest.mark.parametrize(
    ("typed", "code"),
    [
        ("847", "hsn_length"),
        ("84713", "hsn_length"),
        ("847130101", "hsn_length"),
        ("84AB", "hsn_digits"),
        ("८४७१", "hsn_digits"),  # Devanagari digits: not accepted on GST documents
    ],
)
def test_bad_hsn_codes_are_refused(typed, code):
    with pytest.raises(ValidationError) as error:
        clean_hsn(typed)
    assert error.value.code == code
