"""The audit log: services write it, it can't be changed, owners can read it."""

from datetime import UTC, datetime, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django_scopes import scope, scopes_disabled

from apps.businesses import audit, services
from apps.businesses.models import AuditEvent
from apps.businesses.permissions import SystemRole
from apps.businesses.tests.factories import make_business, make_member

pytestmark = pytest.mark.django_db

ACTIVITY = "/activity/"


def events(business):
    with scope(business=business):
        return list(AuditEvent.objects.for_business(business).order_by("created_at", "id"))


def test_services_record_what_happened(business, owner):
    staff = make_member(business, SystemRole.STAFF, full_name="Ravi Patel")
    manager_role = services.system_role(business, SystemRole.MANAGER)
    with scope(business=business):
        services.change_role(membership=staff, role=manager_role, by=owner)
        services.deactivate_member(membership=staff, by=owner)

    actions = [e.action for e in events(business)]
    assert actions == [
        "business.created",
        "member.added",  # the owner
        "member.added",  # Ravi
        "member.role_changed",
        "member.deactivated",
    ]
    changed = events(business)[3]
    assert changed.created_by == owner
    assert changed.target_label == "Ravi Patel"
    assert changed.target_id == staff.public_id
    assert changed.changes == {"role": ["staff", "manager"]}
    assert audit.describe(changed) == "Changed the role of Ravi Patel"
    assert audit.change_lines(changed) == ["Role: Staff → Manager"]


def test_events_cannot_be_changed_or_deleted(business):
    event = events(business)[0]
    with pytest.raises(ValueError):
        event.save()
    with pytest.raises(ValueError):
        event.delete()


def test_secrets_are_refused(business):
    with pytest.raises(ValueError):
        audit.record(business, None, "member.added", changes={"password": ["a", "b"]})
    with pytest.raises(ValueError):
        audit.record(business, None, "no.such.action")


def test_ip_and_browser_come_from_the_request_context(business, owner):
    # RequestIDMiddleware fills this context for every request; set it by hand here.
    from apps.core import request_id

    token = request_id._client.set(("203.0.113.9", "TestBrowser/1.0"))
    try:
        event = audit.record(business, owner, "business.updated", target=business)
    finally:
        request_id._client.reset(token)
    assert event.ip_address == "203.0.113.9"
    assert event.user_agent == "TestBrowser/1.0"


# --- The Activity log page ----------------------------------------------------------------


def test_owner_sees_the_log_in_their_language(owner_client):
    response = owner_client.get(ACTIVITY)
    assert response.status_code == 200
    assert "Created the business" in response.content.decode()

    owner_client.post(reverse("set_language"), {"language": "hi", "next": ACTIVITY})
    html = owner_client.get(ACTIVITY).content.decode()
    assert '<html lang="hi"' in html


def test_manager_cannot_see_the_log(client, business):
    client.force_login(make_member(business, SystemRole.MANAGER).user)
    assert client.get(ACTIVITY).status_code == 403


def test_only_this_businesss_events_are_listed(owner_client):
    other = make_business(name="Elsewhere Traders")
    make_member(other, SystemRole.STAFF, full_name="Somebody Elsewhere")
    html = owner_client.get(ACTIVITY).content.decode()
    assert "Somebody Elsewhere" not in html


def test_filter_by_person_and_area(owner_client, business, owner):
    staff = make_member(business, SystemRole.STAFF, full_name="Ravi Patel")
    with scope(business=business):
        services.deactivate_member(membership=staff, by=owner)
    html = owner_client.get(ACTIVITY, {"person": owner.public_id, "area": "member"}).content
    html = html.decode()
    assert "Turned off Ravi Patel" in html
    assert "Created the business" not in html


def test_filter_by_dates_uses_the_business_time_zone(owner_client, business, owner):
    event = audit.record(business, owner, "business.updated", target=business)
    # 23:30 in India on 1 March is 18:00 UTC on 1 March.
    india_evening = datetime(2026, 3, 1, 18, 0, tzinfo=UTC)
    with scopes_disabled():
        AuditEvent.objects.filter(pk=event.pk).update(created_at=india_evening)
    html = owner_client.get(ACTIVITY, {"since": "2026-03-01", "until": "2026-03-01"}).content
    assert "Changed the business details" in html.decode()
    html = owner_client.get(ACTIVITY, {"since": "2026-03-02"}).content
    assert "Changed the business details" not in html.decode()


def test_end_date_before_start_date_is_an_error(owner_client):
    html = owner_client.get(ACTIVITY, {"since": "2026-03-02", "until": "2026-03-01"}).content
    assert "on or after the start date" in html.decode()


def test_fifty_per_page_newest_first(owner_client, business, owner):
    base = timezone.now() - timedelta(days=1)
    for n in range(55):
        event = audit.record(business, owner, "role.created", label=f"Role {n:02d}")
        with scopes_disabled():
            AuditEvent.objects.filter(pk=event.pk).update(created_at=base + timedelta(minutes=n))
    first = owner_client.get(ACTIVITY).content.decode()
    assert first.count('class="list-row"') == 50
    assert "Role 54" in first
    assert "Page 1 of 2" in first
    second = owner_client.get(ACTIVITY, {"page": 2}).content.decode()
    assert "Role 00" in second


def test_more_page_links_to_the_log_for_owners_only(owner_client, client, business):
    assert ACTIVITY in owner_client.get(reverse("core:more")).content.decode()
    client.force_login(make_member(business, SystemRole.MANAGER).user)
    assert ACTIVITY not in client.get(reverse("core:more")).content.decode()
