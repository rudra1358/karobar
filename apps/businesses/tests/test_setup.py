"""First-login setup: the four-step wizard and the checklist on Home."""

import pytest
from django.urls import reverse
from django_scopes import scope, scopes_disabled

from apps.businesses import setup
from apps.businesses.models import AuditEvent, Business, Invite, Role
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.gst.gstin import check_character
from apps.inventory.models import Item, StockLevel, Unit
from apps.inventory.tests.factories import make_item

SETUP = reverse("businesses:setup")
HOME = reverse("core:home")

pytestmark = pytest.mark.django_db


def with_checksum(first_14: str) -> str:
    """A synthetic GSTIN (never a real one): 14 characters plus the right check character."""
    return first_14 + check_character(first_14)


@pytest.fixture
def new_business():
    return make_business("Patel Hardware", setup_step="details", state="24")


@pytest.fixture
def new_owner_client(client, new_business):
    client.force_login(make_member(new_business, SystemRole.OWNER).user)
    return client


def _reload(business) -> Business:
    return Business.objects.get(pk=business.pk)


def _details(**overrides):
    data = {
        "step": "details",
        "action": "save",
        "name": "Patel Hardware",
        "gst_registered": "False",
        "gstin": "",
        "legal_name": "",
        "state": "24",
        "city": "Rajkot",
        "address": "",
        "pin_code": "360001",
        "phone": "",
        "email": "",
    }
    return {**data, **overrides}


def test_a_new_owner_is_sent_from_home_to_setup(new_owner_client):
    response = new_owner_client.get(HOME)
    assert response.status_code == 302
    assert response.url == SETUP


def test_staff_are_not_sent_to_setup(client, new_business):
    client.force_login(make_member(new_business, SystemRole.STAFF).user)
    assert client.get(HOME).status_code == 200


def test_step_one_saves_details_and_moves_on(new_owner_client, new_business):
    response = new_owner_client.post(SETUP, _details(city="Rajkot "))
    assert response.status_code == 302
    business = _reload(new_business)
    assert business.city == "Rajkot"
    assert business.pin_code == "360001"
    assert business.setup_step == setup.LANGUAGE
    assert business.setup_done == [setup.DETAILS]
    with scopes_disabled():
        event = AuditEvent.objects.get(business=business, action="business.updated")
    assert event.changes["city"] == ["", "Rajkot"]


def test_gstin_is_checked_against_the_state(new_owner_client, new_business):
    maharashtra_gstin = with_checksum("27ABCDE1234F1Z")
    response = new_owner_client.post(
        SETUP, _details(gst_registered="True", gstin=maharashtra_gstin, state="24")
    )
    assert response.status_code == 200
    assert "gstin" in response.context["form"].errors
    assert not _reload(new_business).gst_registered


def test_gst_registered_needs_a_gstin(new_owner_client):
    response = new_owner_client.post(SETUP, _details(gst_registered="True"))
    assert response.context["form"].errors["gstin"] == ["Enter the GSTIN, or choose No"]


def test_a_valid_gstin_is_saved_in_capitals(new_owner_client, new_business):
    gstin = with_checksum("24ABCDE1234F1Z")
    new_owner_client.post(SETUP, _details(gst_registered="True", gstin=gstin.lower()))
    business = _reload(new_business)
    assert business.gst_registered
    assert business.gstin == gstin


def test_skipping_moves_on_without_marking_done(new_owner_client, new_business):
    new_owner_client.post(SETUP, {"step": "details", "action": "skip"})
    business = _reload(new_business)
    assert business.setup_step == setup.LANGUAGE
    assert business.setup_done == []


def _units(business, *keys):
    with scope(business=business):
        return [Unit.objects.get(business=business, system_key=k).public_id for k in keys]


def _active_units(business) -> set[str]:
    with scope(business=business):
        found = Unit.objects.filter(business=business, is_archived=False)
        return set(found.values_list("system_key", flat=True))


def test_language_step_saves_the_language_and_units(new_owner_client, new_business):
    setup.skip(new_business, setup.DETAILS)
    page = new_owner_client.get(SETUP)
    assert page.context["title"] == "Language and units"
    assert 'name="units"' in page.text
    new_owner_client.post(
        SETUP,
        {"step": "language", "default_language": "gu", "units": _units(new_business, "pcs", "kg")},
    )
    business = _reload(new_business)
    assert business.default_language == "gu"
    assert business.setup_step == setup.ITEMS
    assert {setup.LANGUAGE, setup.UNITS} <= set(business.setup_done)
    assert _active_units(business) == {"pcs", "kg"}


def test_units_can_come_back_and_one_is_needed(new_owner_client, new_business):
    setup.skip(new_business, setup.DETAILS)
    new_owner_client.post(
        SETUP, {"step": "language", "default_language": "en", "units": _units(new_business, "kg")}
    )
    response = new_owner_client.post(
        SETUP + "?step=language", {"step": "language", "default_language": "en"}
    )
    assert response.status_code == 200
    assert "Tick at least one unit" in response.text
    new_owner_client.post(
        SETUP,
        {"step": "language", "default_language": "en", "units": _units(new_business, "kg", "box")},
    )
    assert _active_units(new_business) == {"kg", "box"}


def test_an_item_keeps_a_unit_that_was_unticked(new_owner_client, new_business):
    item = make_item(new_business, "Rice", unit_key="kg")
    setup.skip(new_business, setup.DETAILS)
    new_owner_client.post(
        SETUP, {"step": "language", "default_language": "en", "units": _units(new_business, "pcs")}
    )
    with scope(business=new_business):
        assert Item.objects.get(pk=item.pk).unit.system_key == "kg"


def _items_step(business, **rows):
    """The items step's POST, as a browser sends it: every row's unit select has a value."""
    [pcs] = _units(business, "pcs")
    data = {
        **{f"items-{n}-unit": pcs for n in range(5)},
        "step": "items",
        "action": "save",
        "form_key": "6f1d3c2a-0000-4000-8000-000000000001",
        "items-TOTAL_FORMS": "5",
        "items-INITIAL_FORMS": "0",
        "items-MIN_NUM_FORMS": "0",
        "items-MAX_NUM_FORMS": "5",
    }
    return {**data, **rows}


def _at_items_step(business):
    setup.skip(business, setup.DETAILS)
    setup.skip(business, setup.LANGUAGE)


def test_items_step_adds_the_rows_typed_in(new_owner_client, new_business):
    _at_items_step(new_business)
    page = new_owner_client.get(SETUP)
    assert page.context["number"] == 3
    assert page.context["total"] == 4
    pcs, kg = _units(new_business, "pcs", "kg")
    response = new_owner_client.post(
        SETUP,
        _items_step(
            new_business,
            **{
                "items-0-name": "Rice",
                "items-0-unit": kg,
                "items-0-opening_quantity": "25.5",
                "items-1-name": "",
                "items-1-unit": pcs,
                "items-1-opening_quantity": "",
                "items-2-name": "Soap",
                "items-2-unit": pcs,
                "items-2-opening_quantity": "",
            },
        ),
    )
    assert response.status_code == 302
    business = _reload(new_business)
    assert business.setup_step == setup.TEAM
    assert setup.ITEMS in business.setup_done
    with scope(business=business):
        assert sorted(Item.objects.values_list("name", flat=True)) == ["Rice", "Soap"]
        assert StockLevel.objects.get(item__name="Rice").quantity == 25.5


def test_items_step_twice_with_the_same_key_adds_once(new_owner_client, new_business):
    _at_items_step(new_business)
    [pcs] = _units(new_business, "pcs")
    data = _items_step(new_business, **{"items-0-name": "Soap", "items-0-unit": pcs})
    new_owner_client.post(SETUP, data)
    new_owner_client.post(SETUP + "?step=items", data)
    with scope(business=new_business):
        assert Item.objects.count() == 1


def test_items_step_shows_row_problems_and_adds_nothing(new_owner_client, new_business):
    _at_items_step(new_business)
    [pcs] = _units(new_business, "pcs")
    response = new_owner_client.post(
        SETUP,
        _items_step(
            new_business,
            **{
                "items-0-name": "Soap",
                "items-0-unit": pcs,
                "items-1-name": "soap",
                "items-1-unit": pcs,
                "items-2-name": "",
                "items-2-unit": pcs,
                "items-2-opening_quantity": "1.5",
            },
        ),
    )
    assert response.status_code == 200
    assert "Item 3: Enter the item&#x27;s name" in response.text
    response = new_owner_client.post(
        SETUP,
        _items_step(
            new_business,
            **{
                "items-0-name": "Soap",
                "items-0-unit": pcs,
                "items-1-name": "soap",
                "items-1-unit": pcs,
                "items-1-opening_quantity": "2",
            },
        ),
    )
    assert response.status_code == 200
    assert "Item 2:" in response.text
    with scope(business=new_business):
        assert not Item.objects.exists()


def test_items_step_needs_one_row_or_a_skip(new_owner_client, new_business):
    _at_items_step(new_business)
    [pcs] = _units(new_business, "pcs")
    response = new_owner_client.post(SETUP, _items_step(new_business, **{"items-0-unit": pcs}))
    assert "Enter at least one item, or skip this step." in response.text
    new_owner_client.post(SETUP, {"step": "items", "action": "skip"})
    assert _reload(new_business).setup_step == setup.TEAM


def test_items_step_is_done_after_an_import(new_owner_client, new_business):
    _at_items_step(new_business)
    assert 'href="/stock/import/"' in new_owner_client.get(SETUP).text
    make_item(new_business, "Rice", unit_key="kg")  # as if imported from the file
    response = new_owner_client.get(SETUP)
    assert response.url == SETUP
    assert _reload(new_business).setup_step == setup.TEAM


def test_team_step_makes_an_invite_and_finishes(new_owner_client, new_business):
    setup.skip(new_business, setup.DETAILS)
    setup.skip(new_business, setup.LANGUAGE)
    setup.skip(new_business, setup.ITEMS)
    with scopes_disabled():
        staff = Role.objects.get(business=new_business, system_key=SystemRole.STAFF)
    response = new_owner_client.post(
        SETUP,
        {"step": "team", "name": "Ravi", "phone": "98250 12345", "role": staff.public_id},
    )
    assert response.status_code == 200
    assert response.context["share"]["link"].startswith("http://testserver/invite/")
    with scopes_disabled():
        assert Invite.objects.filter(business=new_business, name="Ravi").exists()
    business = _reload(new_business)
    assert business.setup_step == ""
    assert setup.TEAM in business.setup_done


def test_do_this_later_leaves_the_wizard(new_owner_client, new_business):
    response = new_owner_client.post(SETUP, {"action": "later"})
    assert response.url == HOME
    assert _reload(new_business).setup_step == ""
    response = new_owner_client.get(HOME)
    assert response.status_code == 200
    assert [item.step for item in response.context["checklist"]] == list(setup.STEPS)


def test_checklist_shows_what_is_done_and_can_be_hidden(new_owner_client, new_business):
    setup.complete(new_business, setup.DETAILS)
    setup.later(new_business)
    items = new_owner_client.get(HOME).context["checklist"]
    assert [(i.step, i.done) for i in items] == [
        ("details", True),
        ("language", False),
        ("items", False),
        ("team", False),
    ]
    new_owner_client.post(reverse("businesses:setup_hide"))
    assert new_owner_client.get(HOME).context["checklist"] == []


def test_checklist_counts_people_who_joined_another_way(new_business):
    setup.later(new_business)
    make_member(new_business, SystemRole.OWNER)
    make_member(new_business, SystemRole.STAFF)
    team = next(i for i in setup.checklist(new_business) if i.step == setup.TEAM)
    assert team.done


def test_checklist_disappears_when_everything_is_done(new_business):
    for step in setup.STEPS:
        setup.complete(new_business, step, also=(setup.UNITS,) if step == setup.LANGUAGE else ())
    assert setup.checklist(new_business) == []


def test_owners_who_finished_before_phase_3_see_units_and_items_open(new_business):
    new_business.setup_step = ""
    new_business.setup_done = [setup.DETAILS, setup.LANGUAGE, setup.TEAM]
    new_business.save()
    open_steps = [i.step for i in setup.checklist(new_business) if not i.done]
    assert open_steps == [setup.LANGUAGE, setup.ITEMS]
    make_item(new_business, "Rice", unit_key="kg")
    open_steps = [i.step for i in setup.checklist(new_business) if not i.done]
    assert open_steps == [setup.LANGUAGE]


def test_a_step_can_be_redone_from_the_checklist_without_restarting(new_owner_client, new_business):
    setup.later(new_business)
    new_owner_client.post(SETUP + "?step=details", _details())
    business = _reload(new_business)
    assert business.setup_step == ""  # still finished
    assert setup.DETAILS in business.setup_done


def test_the_wizard_is_owner_only(client, new_business):
    client.force_login(make_member(new_business, SystemRole.MANAGER).user)
    assert client.get(SETUP).status_code == 403


def test_settings_page_saves_details_and_ticks_the_checklist(client, new_business):
    client.force_login(make_member(new_business, SystemRole.OWNER).user)
    setup.later(new_business)
    data = {**_details(city="Surat"), "default_language": "hi"}
    response = client.post(reverse("businesses:settings"), data)
    assert response.url == reverse("businesses:settings")
    business = _reload(new_business)
    assert business.city == "Surat"
    assert business.default_language == "hi"
    assert {setup.DETAILS, setup.LANGUAGE} <= set(business.setup_done)


def test_settings_page_is_owner_only(client, new_business):
    client.force_login(make_member(new_business, SystemRole.MANAGER).user)
    assert client.get(reverse("businesses:settings")).status_code == 403
