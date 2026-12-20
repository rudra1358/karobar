"""GSTIN validation. Every GSTIN here is synthetic: built with a made-up PAN (ZZZZZ9999Z
and similar) and our own check character. Never put a real GSTIN in the repository."""

import random
import string

import pytest
from django.core.exceptions import ValidationError

from apps.gst.gstin import ALPHABET, check_character, normalise, validate_gstin


def make_gstin(state="24", pan="ZZZZZ9999Z", entity="1") -> str:
    first_14 = f"{state}{pan}{entity}Z"
    return first_14 + check_character(first_14)


def reference_check_character(first_14: str) -> str:
    """The algorithm as usually published: right to left, doubling the first one seen."""
    factor, total = 2, 0
    for char in reversed(first_14):
        digit = factor * ALPHABET.index(char)
        factor = 1 if factor == 2 else 2
        total += digit // 36 + digit % 36
    return ALPHABET[(36 - total % 36) % 36]


def test_worked_example_from_the_research_notes():
    # RESEARCH_NOTES.md Part C 5.2: a fictitious GSTIN worked out by hand.
    assert check_character("24AAACZ9999K1Z") == "C"


def test_check_character_matches_the_published_algorithm():
    rng = random.Random(2026)
    for _ in range(2000):
        first_14 = "".join(rng.choice(ALPHABET) for _ in range(14))
        assert check_character(first_14) == reference_check_character(first_14)


def test_a_valid_gstin_passes_and_is_normalised():
    gstin = make_gstin()
    messy = f" {gstin[:2]} {gstin[2:7].lower()}-{gstin[7:]} "
    assert normalise(messy) == gstin
    assert validate_gstin(messy) == gstin
    assert validate_gstin(gstin, state_code="24") == gstin


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("24ZZZZZ9999Z1Z", "length"),
        ("24ZZZZZ9999Z1Z12", "length"),
        ("24ZZZZ99999Z1Z5", "format"),  # PAN needs 5 letters first
        ("24ZZZZZ9999Z0Z5", "format"),  # entity number can't be 0
        ("24ZZZZZ9999Z1Y5", "format"),  # 14th character is Z
    ],
)
def test_badly_shaped_gstins_are_refused(value, code):
    with pytest.raises(ValidationError) as error:
        validate_gstin(value)
    assert error.value.code == code


def test_unknown_state_code_is_refused():
    with pytest.raises(ValidationError) as error:
        validate_gstin(make_gstin(state="99"))
    assert error.value.code == "state_unknown"
    assert "99" in error.value.messages[0]


def test_gstin_must_match_the_chosen_state():
    with pytest.raises(ValidationError) as error:
        validate_gstin(make_gstin(state="24"), state_code="27")
    assert error.value.code == "state_mismatch"
    assert "Gujarat" in error.value.messages[0]
    assert "Maharashtra" in error.value.messages[0]


def test_legacy_state_code_is_still_accepted_in_a_gstin():
    assert validate_gstin(make_gstin(state="25"))


def test_wrong_check_character_is_refused():
    gstin = make_gstin()
    wrong = gstin[:14] + ("A" if gstin[14] != "A" else "B")
    with pytest.raises(ValidationError) as error:
        validate_gstin(wrong)
    assert error.value.code == "checksum"


@pytest.mark.parametrize("position", range(2, 14))
def test_any_single_character_typo_is_caught(position):
    gstin = make_gstin()
    pool = string.digits if gstin[position].isdigit() else string.ascii_uppercase
    for replacement in pool:
        if replacement == gstin[position]:
            continue
        typo = gstin[:position] + replacement + gstin[position + 1 :]
        with pytest.raises(ValidationError):
            validate_gstin(typo)


def test_most_swapped_neighbours_are_caught():
    gstin = make_gstin(pan="ABCDE1234F")
    caught = 0
    swaps = [i for i in range(2, 13) if gstin[i] != gstin[i + 1]]
    for i in swaps:
        swapped = gstin[:i] + gstin[i + 1] + gstin[i] + gstin[i + 2 :]
        try:
            validate_gstin(swapped)
        except ValidationError:
            caught += 1
    assert caught == len(swaps)
