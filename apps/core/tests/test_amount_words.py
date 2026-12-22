from decimal import Decimal as D

import pytest

from apps.core.amount_words import number_words, rupees_in_words


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (0, "Zero"),
        (7, "Seven"),
        (15, "Fifteen"),
        (40, "Forty"),
        (99, "Ninety Nine"),
        (100, "One Hundred"),
        (101, "One Hundred One"),
        (1000, "One Thousand"),
        (1001, "One Thousand One"),
        (12345, "Twelve Thousand Three Hundred Forty Five"),
        (100000, "One Lakh"),
        (125000, "One Lakh Twenty Five Thousand"),
        (999999, "Nine Lakh Ninety Nine Thousand Nine Hundred Ninety Nine"),
        (10000000, "One Crore"),
        (12345678, "One Crore Twenty Three Lakh Forty Five Thousand Six Hundred Seventy Eight"),
        (20000000000, "Two Thousand Crore"),
        (1050000000, "One Hundred Five Crore"),
    ],
)
def test_number_words_indian_system(number, words):
    assert number_words(number) == words


def test_rupees_and_paise():
    assert rupees_in_words(D("125000.50")) == (
        "Rupees One Lakh Twenty Five Thousand and Fifty Paise Only"
    )
    assert rupees_in_words(D("1180")) == "Rupees One Thousand One Hundred Eighty Only"
    assert rupees_in_words(D("0.05")) == "Rupees Zero and Five Paise Only"
    assert rupees_in_words(D("0")) == "Rupees Zero Only"


def test_rounds_to_paise_half_up():
    assert rupees_in_words(D("10.005")) == "Rupees Ten and One Paise Only"


def test_the_largest_amount_a_purchase_order_can_hold():
    words = rupees_in_words(D("999999999999.99"))
    assert words.startswith("Rupees Ninety Nine Thousand Nine Hundred Ninety Nine Crore")
    assert words.endswith("and Ninety Nine Paise Only")


def test_refuses_negative_and_float():
    with pytest.raises(ValueError):
        rupees_in_words(D("-1"))
    with pytest.raises(TypeError):
        rupees_in_words(1.5)
