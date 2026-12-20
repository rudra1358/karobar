"""The Team page: who's in the business, invites, roles, turning people off and on."""

import pytest
from django.urls import reverse
from django_scopes import scopes_disabled

from apps.businesses import invites, services
from apps.businesses.models import AuditEvent, Invite, Membership
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_member

pytestmark = pytest.mark.django_db

TEAM = reverse("businesses:team")


def url(name, obj):
    return reverse(f"businesses:{name}", args=[obj.public_id])


@pytest.fixture
def staff(business):
    return make_member(business, SystemRole.STAFF, full_name="Ravi Patel")


def _reload(membership) -> Membership:
    with scopes_disabled():
        return Membership.objects.select_related("role").get(pk=membership.pk)


def _role(business, key):
    return services.system_role(business, key)


def _actions(business):
    with scopes_disabled():
        return list(AuditEvent.objects.filter(business=business).values_list("action", flat=True))


def test_team_lists_people_and_waiting_invites(owner_client, business, owner, staff):
    invites.make_invite(
        business=business,
        role=_role(business, SystemRole.STAFF),
        name="Meena Shah",
        phone="+919812300077",
        by=owner,
    )
    services.deactivate_member(membership=make_member(business, SystemRole.STAFF), by=owner)
    response = owner_client.get(TEAM)
    assert response.status_code == 200
    assert staff in response.context["active"]
    assert len(response.context["turned_off"]) == 1
    assert [i.name for i in response.context["waiting"]] == ["Meena Shah"]
    assert response.context["counted"] == 3  # owner, Ravi, Meena's invite
    assert "Ravi Patel" in response.content.decode()


def test_staff_cannot_open_the_team_page(client, staff):
    client.force_login(staff.user)
    assert client.get(TEAM).status_code == 403


def test_invite_from_the_team_page(owner_client, business):
    response = owner_client.post(
        reverse("businesses:team_invite"),
        {
            "name": "Meena Shah",
            "phone": "98123 00077",
            "role": _role(business, SystemRole.ACCOUNTANT).public_id,
        },
    )
    assert response.status_code == 200
    assert "https://wa.me/919812300077" in response.content.decode()
    with scopes_disabled():
        invite = Invite.objects.get(business=business)
    assert invite.role.system_key == SystemRole.ACCOUNTANT


def test_invite_refused_when_the_team_is_full(owner_client, business):
    services.set_member_limit(business=business, limit=1, by=None)
    response = owner_client.post(
        reverse("businesses:team_invite"),
        {
            "name": "Meena Shah",
            "phone": "98123 00077",
            "role": _role(business, SystemRole.STAFF).public_id,
        },
    )
    assert response.status_code == 200
    assert "can have 1 people" in response.content.decode()
    with scopes_disabled():
        assert not Invite.objects.filter(business=business).exists()


def test_invite_form_refuses_a_role_from_another_business(owner_client, business):
    from apps.businesses.tests.factories import make_business

    other = make_business("Other Traders")
    response = owner_client.post(
        reverse("businesses:team_invite"),
        {
            "name": "Meena Shah",
            "phone": "98123 00077",
            "role": _role(other, SystemRole.OWNER).public_id,
        },
    )
    assert "role" in response.context["form"].errors


def test_change_role(owner_client, business, staff):
    response = owner_client.post(
        url("team_role", staff), {"role": _role(business, SystemRole.MANAGER).public_id}
    )
    assert response.url == TEAM
    assert _reload(staff).role.system_key == SystemRole.MANAGER
    assert "member.role_changed" in _actions(business)


def test_the_last_owner_cannot_stop_being_owner(owner_client, business, owner):
    with scopes_disabled():
        mine = Membership.objects.get(business=business, user=owner)
    response = owner_client.post(
        url("team_role", mine), {"role": _role(business, SystemRole.MANAGER).public_id}
    )
    assert response.status_code == 400
    assert "at least one Owner" in response.content.decode()
    assert _reload(mine).role.is_owner


def test_an_owner_who_steps_down_goes_home(owner_client, business, owner):
    make_member(business, SystemRole.OWNER)
    with scopes_disabled():
        mine = Membership.objects.get(business=business, user=owner)
    response = owner_client.post(
        url("team_role", mine), {"role": _role(business, SystemRole.MANAGER).public_id}
    )
    assert response.url == reverse("core:home")
    assert owner_client.get(TEAM).status_code == 403


def test_turn_off_and_back_on(owner_client, business, staff):
    response = owner_client.post(url("team_turn_off", staff))
    assert response.url == TEAM
    assert not _reload(staff).is_active

    response = owner_client.post(url("team_turn_on", staff))
    assert response.url == TEAM
    assert _reload(staff).is_active
    assert {"member.deactivated", "member.reactivated"} <= set(_actions(business))


def test_turned_off_people_cannot_open_the_business(owner_client, client, business, staff):
    owner_client.post(url("team_turn_off", staff))
    client.force_login(staff.user)
    response = client.get(reverse("core:home"))
    assert response.status_code == 403
    assert "not part of a business" in response.content.decode()


def test_the_last_owner_cannot_turn_themselves_off(owner_client, business, owner):
    with scopes_disabled():
        mine = Membership.objects.get(business=business, user=owner)
    response = owner_client.post(url("team_turn_off", mine), follow=True)
    assert "at least one Owner" in response.content.decode()
    assert _reload(mine).is_active


def test_turning_back_on_respects_the_team_size(owner_client, business, owner, staff):
    services.deactivate_member(membership=staff, by=owner)
    services.set_member_limit(business=business, limit=1, by=None)
    response = owner_client.post(url("team_turn_on", staff), follow=True)
    assert "can have 1 people" in response.content.decode()
    assert not _reload(staff).is_active


def test_cancel_an_invite(owner_client, business, owner):
    invite, token = invites.make_invite(
        business=business,
        role=_role(business, SystemRole.STAFF),
        name="Meena Shah",
        phone="+919812300077",
        by=owner,
    )
    response = owner_client.post(url("team_invite_cancel", invite))
    assert response.url == TEAM
    invite.refresh_from_db()
    assert invite.status == Invite.Status.REVOKED
    assert invites.find_invite(token).is_usable is False


def test_member_page_shows_details_and_role_choices(owner_client, business, staff):
    response = owner_client.get(url("team_member", staff))
    html = response.content.decode()
    assert response.status_code == 200
    assert "Ravi Patel" in html
    assert f'value="{_role(business, SystemRole.STAFF).public_id}"' in html
    # The Team item in the menu is marked as the current section.
    team_links = [link for link in response.context["nav_primary"] if link.key == "team"]
    assert team_links and team_links[0].current
