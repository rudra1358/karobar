"""First-login setup: the three-step wizard and the checklist on Home."""

import pytest
from django.urls import reverse
from django_scopes import scopes_disabled

from apps.businesses import setup
from apps.businesses.models import AuditEvent, Business, Invite, Role
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.gst.gstin import check_character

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


def test_language_step(new_owner_client, new_business):
    setup.skip(new_business, setup.DETAILS)
    new_owner_client.post(SETUP, {"step": "language", "default_language": "gu"})
    business = _reload(new_business)
    assert business.default_language == "gu"
    assert business.setup_step == setup.TEAM


def test_team_step_makes_an_invite_and_finishes(new_owner_client, new_business):
    setup.skip(new_business, setup.DETAILS)
    setup.skip(new_business, setup.LANGUAGE)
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
        setup.complete(new_business, step)
    assert setup.checklist(new_business) == []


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
