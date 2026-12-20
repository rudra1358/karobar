"""The tenant middleware, the decorators, {% can %} and the business switcher."""

from datetime import timedelta

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.template import Context, Template, TemplateSyntaxError
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from django_scopes import scope, scopes_disabled

from apps.businesses import services
from apps.businesses.decorators import MEMBER, permission_required
from apps.businesses.middleware import SESSION_KEY
from apps.businesses.models import Business, Membership, Role
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member
from apps.core.views import home

pytestmark = [pytest.mark.django_db, pytest.mark.urls("apps.businesses.tests.urls")]


def sign_in_as(client, membership):
    client.force_login(membership.user)
    return client


def test_a_member_gets_their_business_and_a_scope(owner_client, business):
    response = owner_client.get("/t/member/")
    assert response.status_code == 200
    assert response.content == b"roles=4"  # only this business's roles, though 8 exist
    assert owner_client.session[SESSION_KEY] == str(business.public_id)


def test_scope_hides_other_businesses_even_without_for_business(owner_client):
    make_business(name="Other Traders")
    assert owner_client.get("/t/member/").content == b"roles=4"


def test_no_business_page(user_client):
    response = user_client.get(reverse("core:home"))
    assert response.status_code == 403
    assert "not part of a business yet" in response.content.decode()


def test_deactivated_member_has_no_business(client, business, owner):
    staff = make_member(business, SystemRole.STAFF)
    with scope(business=business):
        services.deactivate_member(membership=staff, by=owner)
    sign_in_as(client, staff)
    assert client.get(reverse("core:home")).status_code == 403


def test_paused_business_shows_the_paused_page(owner_client, business):
    Business.objects.filter(pk=business.pk).update(status=Business.Status.SUSPENDED)
    response = owner_client.get(reverse("core:home"))
    assert response.status_code == 403
    assert "This business is paused" in response.content.decode()
    assert owner_client.get("/t/member/").status_code == 403


def test_anonymous_visitors_go_to_sign_in(client):
    response = client.get("/t/team/")
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("accounts:login"))


@pytest.mark.parametrize(
    ("role_key", "status"),
    [(SystemRole.OWNER, 200), (SystemRole.MANAGER, 403), (SystemRole.STAFF, 403)],
)
def test_permission_required(client, business, role_key, status):
    sign_in_as(client, make_member(business, role_key))
    assert client.get("/t/team/").status_code == status


def test_permission_required_rejects_unknown_codes():
    with pytest.raises(ImproperlyConfigured):
        permission_required("team.mange")


def test_views_say_what_they_require():
    assert home.required_permission == MEMBER


def test_another_businesss_object_is_404_and_ours_is_200(owner_client, business):
    other = make_business(name="Other Traders")
    theirs = services.system_role(other, SystemRole.STAFF)
    ours = services.system_role(business, SystemRole.STAFF)
    assert owner_client.get(f"/t/role/{theirs.public_id}/").status_code == 404
    assert owner_client.get(f"/t/role/{ours.public_id}/").status_code == 200


def test_unscoped_tenant_queries_raise():
    from django_scopes.exceptions import ScopeError

    with pytest.raises(ScopeError):
        list(Role.objects.all())


# --- Choosing and switching businesses ---------------------------------------------------


def test_most_recently_used_business_is_chosen_first(client, owner):
    second = make_business(name="Second Store")
    make_member(second, SystemRole.MANAGER, user=owner)
    with scopes_disabled():
        Membership.objects.filter(user=owner, business=second).update(last_seen_at=timezone.now())
    client.force_login(owner)
    client.get(reverse("core:home"))
    assert client.session[SESSION_KEY] == str(second.public_id)


def test_switching_business(owner_client, owner, business):
    second = make_business(name="Second Store")
    make_member(second, SystemRole.STAFF, user=owner)
    html = owner_client.get(reverse("core:home")).content.decode()
    assert "Second Store" in html  # the switcher lists it

    response = owner_client.post(reverse("businesses:switch"), {"business": second.public_id})
    assert response.status_code == 302
    assert owner_client.session[SESSION_KEY] == str(second.public_id)
    assert owner_client.get("/t/team/").status_code == 403  # Staff there


def test_switching_to_someone_elses_business_is_404(owner_client):
    other = make_business(name="Not Mine")
    response = owner_client.post(reverse("businesses:switch"), {"business": other.public_id})
    assert response.status_code == 404


def test_switch_needs_post(owner_client):
    assert owner_client.get(reverse("businesses:switch")).status_code == 405


def test_a_member_of_a_paused_business_can_switch_away(owner_client, owner, business):
    second = make_business(name="Second Store")
    make_member(second, SystemRole.OWNER, user=owner)
    owner_client.post(reverse("businesses:switch"), {"business": business.public_id})
    Business.objects.filter(pk=business.pk).update(status=Business.Status.SUSPENDED)
    assert "Second Store" in owner_client.get(reverse("core:home")).content.decode()
    owner_client.post(reverse("businesses:switch"), {"business": second.public_id})
    assert owner_client.get(reverse("core:home")).status_code == 200


# --- last_seen_at and {% can %} ------------------------------------------------------------


def test_last_seen_is_updated_at_most_every_5_minutes(owner_client, owner):
    owner_client.get(reverse("core:home"))
    with scopes_disabled():
        first = Membership.objects.get(user=owner).last_seen_at
    owner_client.get(reverse("core:home"))
    with scopes_disabled():
        assert Membership.objects.get(user=owner).last_seen_at == first
        Membership.objects.filter(user=owner).update(
            last_seen_at=timezone.now() - timedelta(minutes=6)
        )
    owner_client.get(reverse("core:home"))
    with scopes_disabled():
        assert Membership.objects.get(user=owner).last_seen_at > first - timedelta(minutes=1)


@pytest.mark.parametrize(
    ("role_key", "shown"), [(SystemRole.OWNER, "yes"), (SystemRole.STAFF, "no")]
)
def test_can_tag(business, role_key, shown):
    request = RequestFactory().get("/")
    request.membership = make_member(business, role_key)
    template = Template(
        '{% load access %}{% can "team.manage" as ok %}{% if ok %}yes{% else %}no{% endif %}'
    )
    assert template.render(Context({"request": request})) == shown


def test_can_tag_without_a_business_is_false():
    request = RequestFactory().get("/")
    template = Template('{% load access %}{% can "items.view" as ok %}{{ ok }}')
    assert template.render(Context({"request": request})) == "False"


def test_can_tag_rejects_unknown_codes():
    with pytest.raises(TemplateSyntaxError):
        Template('{% load access %}{% can "items.veiw" as ok %}').render(Context({}))
