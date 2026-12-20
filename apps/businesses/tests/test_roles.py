"""The Roles page: standard roles are read-only; the business's own roles can be made,
changed, archived and restored, and changes reach the people who have them at once."""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django_scopes import scopes_disabled

from apps.businesses import audit, invites, roles, services
from apps.businesses.models import AuditEvent, Role
from apps.businesses.permissions import SystemRole

pytestmark = pytest.mark.django_db

ROLES = reverse("businesses:roles")


def url(name, role):
    return reverse(f"businesses:{name}", args=[role.public_id])


@pytest.fixture
def counter(business, owner):
    return roles.create_role(
        business=business, name="Counter staff", permissions=["items.view"], by=owner
    )


def test_list_shows_standard_and_own_roles(owner_client, counter):
    response = owner_client.get(ROLES)
    assert response.status_code == 200
    labels = [str(r.label) for r in response.context["current"]]
    assert labels == ["Owner", "Manager", "Staff", "Accountant", "Counter staff"]


def test_create_a_role_from_the_form(owner_client, business):
    response = owner_client.post(
        reverse("businesses:role_create"),
        {"name": "  Godown   in-charge ", "permissions": ["stock.view", "stock.adjust"]},
    )
    assert response.url == ROLES
    with scopes_disabled():
        role = Role.objects.get(business=business, name="Godown in-charge")
    assert role.permissions == ["stock.adjust", "stock.view"]


def test_owner_only_permissions_are_not_offered(owner_client):
    response = owner_client.get(reverse("businesses:role_create"))
    codes = [code for code, _label in response.context["form"].fields["permissions"].choices]
    assert "team.manage" not in codes
    assert "items.view" in codes


def test_owner_only_permissions_are_refused_by_the_service(business, owner):
    with pytest.raises(ValidationError):
        roles.create_role(business=business, name="Boss", permissions=["team.manage"], by=owner)


@pytest.mark.parametrize("name", ["Manager", "manager", "મેનેજર", "counter STAFF"])
def test_names_must_not_repeat_a_role(business, owner, counter, name):
    with pytest.raises(ValidationError) as error:
        roles.create_role(business=business, name=name, permissions=[], by=owner)
    assert "name" in error.value.message_dict


def test_changing_a_role_applies_at_once_and_is_logged(owner_client, client, business, counter):
    from apps.businesses.tests.factories import make_member

    member = services.add_member(
        business=business,
        user=make_member(business, SystemRole.STAFF).user,
        role=counter,
    )
    assert not member.has_perm("stock.view")
    response = owner_client.post(
        url("role_detail", counter), {"name": "Counter staff", "permissions": ["stock.view"]}
    )
    assert response.url == ROLES
    member.role.refresh_from_db()
    assert member.has_perm("stock.view")
    assert not member.has_perm("items.view")
    with scopes_disabled():
        event = AuditEvent.objects.filter(action="role.updated").get()
    assert audit.change_lines(event) == [
        "Now allowed: See stock levels",
        "No longer allowed: See items",
    ]


def test_standard_roles_are_read_only(owner_client, business):
    manager = services.system_role(business, SystemRole.MANAGER)
    response = owner_client.get(url("role_detail", manager))
    assert response.status_code == 200
    assert "businesses/role_system.html" in [t.name for t in response.templates]
    before = list(manager.permissions)
    owner_client.post(url("role_detail", manager), {"name": "Boss", "permissions": []})
    manager.refresh_from_db()
    assert manager.permissions == before
    with pytest.raises(ValidationError):
        roles.update_role(role=manager, name="Boss", permissions=[], by=None)


def test_a_role_in_use_cannot_be_archived(owner_client, business, counter):
    from apps.businesses.tests.factories import make_member

    services.change_role(membership=make_member(business, SystemRole.STAFF), role=counter, by=None)
    response = owner_client.post(url("role_archive", counter), follow=True)
    assert "People have this role" in response.content.decode()
    counter.refresh_from_db()
    assert not counter.is_archived


def test_a_role_with_a_waiting_invite_cannot_be_archived(business, owner, counter):
    invites.make_invite(
        business=business, role=counter, name="Meena", phone="+919812300077", by=owner
    )
    with pytest.raises(ValidationError):
        roles.archive_role(role=counter, by=owner)


def test_archive_and_restore(owner_client, business, counter):
    owner_client.post(url("role_archive", counter))
    counter.refresh_from_db()
    assert counter.is_archived
    response = owner_client.get(ROLES)
    assert counter not in response.context["current"]
    assert counter in response.context["archived"]
    # An archived role can't be given to anyone.
    with pytest.raises(ValidationError):
        services.check_role_belongs(business, counter)

    owner_client.post(url("role_restore", counter))
    counter.refresh_from_db()
    assert not counter.is_archived


def test_standard_roles_cannot_be_archived(business, owner):
    with pytest.raises(ValidationError):
        roles.archive_role(role=services.system_role(business, SystemRole.STAFF), by=owner)
