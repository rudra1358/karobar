from decimal import Decimal

import pytest
from django.template import Context, Template

from apps.core.formatting import format_indian, format_inr, group_indian


@pytest.mark.parametrize(
    ("digits", "grouped"),
    [
        ("0", "0"),
        ("999", "999"),
        ("1000", "1,000"),
        ("99999", "99,999"),
        ("100000", "1,00,000"),  # one lakh
        ("1234567", "12,34,567"),
        ("10000000", "1,00,00,000"),  # one crore
        ("123456789012", "1,23,45,67,89,012"),
    ],
)
def test_group_indian(digits, grouped):
    assert group_indian(digits) == grouped


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("0"), "₹0.00"),
        (Decimal("5"), "₹5.00"),
        (Decimal("125000"), "₹1,25,000.00"),
        (Decimal("1234567.891"), "₹12,34,567.89"),
        (Decimal("2.345"), "₹2.35"),  # half-up, not banker's rounding
        (Decimal("2.335"), "₹2.34"),
        (Decimal("-500"), "-₹500.00"),
        (Decimal("-0.001"), "₹0.00"),  # rounds to zero: no "-₹0.00"
        (Decimal("99999999999.99"), "₹99,99,99,99,999.99"),  # largest Decimal(14,2) - ish
        (125000, "₹1,25,000.00"),
        ("125000.5", "₹1,25,000.50"),
    ],
)
def test_format_inr(value, expected):
    assert format_inr(value) == expected


def test_format_inr_whole_rupees():
    assert format_inr(Decimal("125000.49"), places=0) == "₹1,25,000"
    assert format_inr(Decimal("125000.50"), places=0) == "₹1,25,001"


def test_quantities_with_three_decimals():
    assert format_indian(Decimal("1250.5"), places=3) == "1,250.500"


def test_float_is_refused():
    with pytest.raises(TypeError, match="never float"):
        format_inr(0.1)


@pytest.mark.parametrize("bad", ["abc", "NaN", "Infinity", ""])
def test_non_numbers_are_refused(bad):
    with pytest.raises(ValueError):
        format_inr(bad)


def test_template_filters():
    template = Template("{% load core %}{{ a|inr }} {{ a|inr:0 }} {{ q|indian:3 }} [{{ n|inr }}]")
    html = template.render(Context({"a": Decimal("125000"), "q": Decimal("12.5"), "n": None}))
    assert html == "₹1,25,000.00 ₹1,25,000 12.500 []"
