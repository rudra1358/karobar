from decimal import Decimal

import pytest
from django.template import Context, Template

from apps.core.formatting import format_indian, format_inr, format_quantity, group_indian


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


def test_phone_numbers_are_shown_the_indian_way():
    from phonenumber_field.phonenumber import PhoneNumber

    from apps.core.formatting import format_phone

    assert format_phone(PhoneNumber.from_string("+919812300050")) == "98123 00050"
    assert format_phone(PhoneNumber.from_string("+442079460000")) == "+44 20 7946 0000"
    assert format_phone(None) == ""


def test_last_active_in_plain_words():
    from datetime import timedelta

    from django.utils import timezone

    from apps.core.templatetags.core import last_active

    now = timezone.localtime()
    assert last_active(None) == "Hasn't opened the business yet"
    assert last_active(now) == "Last active today"
    assert last_active(now - timedelta(days=1)) == "Last active yesterday"
    assert last_active(now - timedelta(days=3)) == "Last active 3 days ago"
    old = now - timedelta(days=45)
    assert last_active(old) == f"Last active on {old:%d/%m/%Y}"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("0"), "0"),
        (Decimal("0.000"), "0"),
        (Decimal("2.500"), "2.5"),
        (Decimal("2.125"), "2.125"),
        (Decimal("1250.000"), "1,250"),
        (Decimal("125000.75"), "1,25,000.75"),
        (Decimal("-3.000"), "-3"),
        (Decimal("0.0004"), "0"),  # below the 3 decimals quantities have
        (7, "7"),
    ],
)
def test_format_quantity(value, expected):
    assert format_quantity(value) == expected


def test_qty_filter():
    rendered = Template("{% load core %}{{ a|qty }}|{{ b|qty }}").render(
        Context({"a": Decimal("1250.500"), "b": None})
    )
    assert rendered == "1,250.5|"
