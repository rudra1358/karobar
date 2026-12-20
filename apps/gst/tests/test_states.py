from django.utils import translation

from apps.gst.states import BY_CODE, STATES, get_state, state_choices


def test_codes_are_unique_two_digit_strings():
    codes = [state.code for state in STATES]
    assert len(codes) == len(set(codes))
    assert all(len(code) == 2 and code.isdigit() for code in codes)


def test_known_codes():
    assert str(get_state("24").name) == "Gujarat"
    assert str(get_state("27").name) == "Maharashtra"
    assert str(get_state("37").name) == "Andhra Pradesh"
    assert get_state("28") is None  # pre-2014 Andhra Pradesh: never used in GST
    assert get_state("99") is None


def test_utgst_applies_only_to_union_territories():
    assert all(state.union_territory for state in STATES if state.utgst)
    assert BY_CODE["04"].utgst  # Chandigarh
    assert not BY_CODE["07"].utgst  # Delhi has a legislature: SGST


def test_choices_leave_out_legacy_codes_and_are_sorted_by_name():
    choices = state_choices()
    codes = [code for code, _ in choices]
    assert "25" not in codes
    assert "26" in codes
    names = [name for _, name in choices]
    assert names == sorted(names)


def test_state_names_are_translated():
    with translation.override("gu"):
        gujarat = dict(state_choices())["24"]
    assert gujarat != "Gujarat", "missing draft Gujarati name"
