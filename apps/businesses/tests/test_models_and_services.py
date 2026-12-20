"""Businesses, roles, memberships: the tenant guard and the "always one Owner" rule."""

import threading

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django_scopes import ScopeError, scope

from apps.businesses import permissions, services
from apps.businesses.models import Business, Membership, Role
from apps.businesses.permissions import SystemRole
from apps.gst.gstin import check_character

from .factories import make_business, make_member

pytestmark = pytest.mark.django_db


def synthetic_gstin(state="24"):
    first_14 = f"{state}ZZZZZ9999Z1Z"
    return first_14 + check_character(first_14)


# --- Creating a business ------------------------------------------------------------


def test_new_business_gets_the_four_system_roles():
    business = make_business()
    with scope(business=business):
        roles = {r.system_key: r for r in Role.objects.for_business(business)}
    assert set(roles) == {"owner", "manager", "staff", "accountant"}
    assert set(roles["owner"].permissions) == permissions.ALL_CODES
    assert not set(roles["manager"].permissions) & permissions.OWNER_ONLY
    assert "prices.purchase.view" not in roles["staff"].permissions


def test_gst_registered_business_needs_a_valid_gstin_for_its_state():
    with pytest.raises(ValidationError) as error:
        make_business(state="24", gst_registered=True)
    assert "gstin" in error.value.message_dict
    with pytest.raises(ValidationError):
        make_business(state="27", gst_registered=True, gstin=synthetic_gstin("24"))
    business = make_business(state="24", gst_registered=True, gstin=synthetic_gstin().lower())
    assert business.gstin == synthetic_gstin()


def test_gstin_is_cleared_when_not_registered():
    business = make_business(state="24", gst_registered=False, gstin=synthetic_gstin())
    assert business.gstin == ""


def test_pin_code_is_checked():
    with pytest.raises(ValidationError):
        make_business(pin_code="012345")
    assert make_business(pin_code="380001").pin_code == "380001"


# --- The tenant guard (django-scopes) ------------------------------------------------------


def test_queries_without_a_business_scope_are_refused():
    make_business()
    with pytest.raises(ScopeError):
        list(Role.objects.all())
    with pytest.raises(ScopeError):
        Role.objects.filter(system_key="owner").count()


def test_scope_shows_only_that_businesss_rows():
    a, b = make_business("A Traders"), make_business("B Traders")
    with scope(business=b):
        assert {r.business_id for r in Role.objects.all()} == {b.pk}
        # Even an explicit filter for business A finds nothing inside B's scope.
        assert not Role.objects.for_business(a).exists()


def test_for_business_needs_a_business():
    business = make_business()
    with scope(business=business), pytest.raises(ValueError):
        Role.objects.for_business(None)


# --- Roles and permissions -----------------------------------------------------------------


def test_custom_role_cannot_have_unknown_or_owner_only_permissions():
    business = make_business()
    role = Role(business=business, name="Godown", permissions=["no.such.thing"])
    # full_clean() checks uniqueness with a query, so it needs the business scope too.
    with scope(business=business):
        with pytest.raises(ValidationError):
            role.full_clean()
        role.permissions = ["team.manage"]
        with pytest.raises(ValidationError):
            role.full_clean()
        role.permissions = ["stock.adjust"]
        role.full_clean()


def test_has_perm():
    business = make_business()
    owner = make_member(business, SystemRole.OWNER)
    staff = make_member(business, SystemRole.STAFF)
    assert owner.has_perm("team.manage")
    assert owner.has_perm("purchasing.po.approve")
    assert not owner.has_perm("made.up")
    assert staff.has_perm("stock.adjust")
    assert not staff.has_perm("prices.purchase.view")
    assert not staff.has_perm("team.manage")
    staff.is_active = False
    assert not staff.has_perm("stock.adjust")


def test_system_role_labels_are_translated():
    from django.utils import translation

    with translation.override("hi"):
        assert str(SystemRole.LABELS["owner"]) != "Owner", "missing draft Hindi label"


# --- Memberships and the last Owner -----------------------------------------------------


def test_a_person_joins_a_business_once():
    business = make_business()
    member = make_member(business, SystemRole.STAFF)
    again = make_member(business, SystemRole.MANAGER, user=member.user)
    assert again.pk == member.pk
    assert again.role.system_key == SystemRole.MANAGER


def test_member_limit():
    business = make_business(max_members=2)
    make_member(business)
    make_member(business, SystemRole.STAFF)
    with pytest.raises(ValidationError) as error:
        make_member(business, SystemRole.STAFF)
    assert error.value.code == "member_limit"


def test_role_must_belong_to_the_same_business():
    a, b = make_business("A Traders"), make_business("B Traders")
    member = make_member(a, SystemRole.STAFF)
    with pytest.raises(ValidationError):
        services.change_role(
            membership=member, role=services.system_role(b, SystemRole.MANAGER), by=None
        )


def test_the_last_owner_cannot_be_removed_or_demoted():
    business = make_business()
    owner = make_member(business)
    with pytest.raises(ValidationError) as error:
        services.deactivate_member(membership=owner, by=owner.user)
    assert error.value.code == "last_owner"
    with pytest.raises(ValidationError):
        services.change_role(
            membership=owner, role=services.system_role(business, SystemRole.STAFF), by=None
        )


def test_an_owner_can_leave_when_another_owner_remains():
    business = make_business()
    first, second = make_member(business), make_member(business)
    services.deactivate_member(membership=first, by=second.user)
    first.refresh_from_db()
    assert not first.is_active


@pytest.mark.django_db(transaction=True)
def test_two_owners_removing_each_other_at_once_leaves_one():
    """Two requests at the same moment: the row lock makes the second wait and refuse."""
    business = make_business()
    first, second = make_member(business), make_member(business)
    results, barrier = {}, threading.Barrier(2)

    def remove(membership, key):
        barrier.wait()
        try:
            services.deactivate_member(membership=membership, by=None)
            results[key] = "removed"
        except ValidationError:
            results[key] = "refused"
        finally:
            connection.close()

    threads = [
        threading.Thread(target=remove, args=(first, "first")),
        threading.Thread(target=remove, args=(second, "second")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results.values()) == ["refused", "removed"]
    with scope(business=business):
        active_owners = Membership.objects.filter(is_active=True, role__system_key="owner")
        assert active_owners.count() == 1


def test_business_is_not_a_tenant_model():
    # The business list itself isn't scoped: the operator area and the switcher need it.
    make_business()
    assert Business.objects.count() == 1
