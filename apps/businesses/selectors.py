"""Read-only queries about businesses that don't fit `Model.objects.for_business(b)`.

`memberships_of(user)` looks across businesses on purpose: it answers "which businesses
may this person open?", before any business is chosen. It is scoped by the person
instead, and it is the only cross-business query outside the operator area.
"""

from django_scopes import scopes_disabled

from .models import Membership


def memberships_of(user) -> list[Membership]:
    """This person's active memberships (businesses that are paused included)."""
    with scopes_disabled():
        return list(
            Membership.objects.filter(user=user, is_active=True)
            .select_related("business", "role")
            .order_by("business__name", "business_id")
        )
