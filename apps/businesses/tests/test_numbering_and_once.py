"""Document numbers and the double-submit guard (D-011)."""

import uuid
from datetime import date

import pytest
from django.db import transaction

from apps.businesses.idempotency import AlreadySaved, OnceForm, claim
from apps.businesses.numbering import financial_year, format_number, take_number
from apps.businesses.tests.factories import make_business
from tests.concurrency import run_at_once

pytestmark = pytest.mark.django_db


def _take(business, doc_type="item", year=""):
    with transaction.atomic():
        return take_number(business, doc_type, year)


def test_numbers_count_up_per_business_and_kind():
    first, second = make_business(), make_business(name="Other")
    assert [_take(first), _take(first), _take(first)] == [1, 2, 3]
    assert _take(second) == 1  # each business has its own numbers
    assert _take(first, "po", "2026-27") == 1  # and each kind and year
    assert _take(first, "po", "2027-28") == 1


def test_a_number_is_given_back_when_the_save_fails():
    business = make_business()
    with pytest.raises(ZeroDivisionError), transaction.atomic():
        take_number(business, "item")
        raise ZeroDivisionError  # the document failed to save
    assert _take(business) == 1


@pytest.mark.django_db(transaction=True)  # a normal test already runs in a transaction
def test_take_number_refuses_to_run_outside_a_transaction():
    with pytest.raises(RuntimeError):
        take_number(make_business(), "item")


@pytest.mark.django_db(transaction=True)
def test_two_saves_at_the_same_moment_get_different_numbers():
    business = make_business()
    outcomes = run_at_once(*[lambda: _take(business) for _ in range(4)])
    assert sorted(outcomes) == [1, 2, 3, 4]


def test_a_form_key_is_claimed_once():
    business = make_business()
    key = uuid.uuid4()
    with transaction.atomic():
        claim(business, key)
    with pytest.raises(AlreadySaved), transaction.atomic():
        claim(business, key)
    # The same key in another business is a different form.
    with transaction.atomic():
        claim(make_business(name="Other"), key)


def test_no_key_means_no_check():
    business = make_business()
    with transaction.atomic():
        claim(business, None)
        claim(business, None)


@pytest.mark.django_db(transaction=True)
def test_a_double_submit_at_the_same_moment_is_saved_once():
    business, key = make_business(), uuid.uuid4()

    def save():
        with transaction.atomic():
            claim(business, key)
        return "saved"

    outcomes = run_at_once(save, save)
    assert sorted(map(type, outcomes), key=str) == sorted([str, AlreadySaved], key=str)


def test_once_form_gives_each_new_form_its_own_key():
    first, second = OnceForm(), OnceForm()
    assert first.initial["form_key"] != second.initial["form_key"]
    bound = OnceForm(data={"form_key": str(first.initial["form_key"])})
    assert bound.is_valid()
    assert bound.cleaned_data["form_key"] == first.initial["form_key"]


@pytest.mark.parametrize(
    ("day", "start", "label"),
    [
        (date(2026, 4, 1), 4, "2026-27"),
        (date(2027, 3, 31), 4, "2026-27"),
        (date(2027, 4, 1), 4, "2027-28"),
        (date(2099, 12, 31), 4, "2099-00"),
        (date(2026, 12, 22), 1, "2026"),
        (date(2026, 6, 30), 7, "2025-26"),
    ],
)
def test_financial_year(day, start, label):
    assert financial_year(day, start) == label


def test_financial_year_refuses_a_month_that_does_not_exist():
    with pytest.raises(ValueError):
        financial_year(date(2026, 1, 1), 13)


def test_document_number_format():
    assert format_number("PO", "2026-27", 1) == "PO/2026-27/0001"
    assert format_number("GRN", "2026-27", 12345) == "GRN/2026-27/12345"
    assert format_number("", "2026", 7) == "2026/0007"
