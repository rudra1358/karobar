"""Which business is this request for? (D-006)

Middleware is code that runs around every view: the part before `get_response()` runs
on the way in, the part after on the way out. This one runs after Django has worked out
`request.user` (AuthenticationMiddleware) and sets:

- `request.memberships`: the person's active memberships, for the business switcher;
- `request.membership` and `request.business`: the business this request is for. The
  choice is kept in the session; with none chosen yet, the business used most recently.
  If that business is paused, both stay None and `request.paused_business` is set;
- a django-scopes *scope* for that business around the view, so every tenant query in
  it is limited to this business, and a query with no business at all raises an error.

Views don't read the session themselves; they use the decorators in decorators.py.
"""

from datetime import timedelta

from django.utils import timezone
from django_scopes import scope

from .models import Membership
from .selectors import memberships_of

SESSION_KEY = "business"
# "Last active" on the Team page is updated at most this often, not on every click.
LAST_SEEN_EVERY = timedelta(minutes=5)


def _choose(request, memberships: list[Membership]) -> Membership | None:
    wanted = request.session.get(SESSION_KEY)
    for membership in memberships:
        if str(membership.business.public_id) == wanted:
            return membership
    if not memberships:
        request.session.pop(SESSION_KEY, None)
        return None
    oldest = timezone.now() - timedelta(days=36500)
    chosen = max(memberships, key=lambda m: m.last_seen_at or oldest)
    request.session[SESSION_KEY] = str(chosen.business.public_id)
    return chosen


def _touch(membership: Membership) -> None:
    now = timezone.now()
    if membership.last_seen_at is None or now - membership.last_seen_at > LAST_SEEN_EVERY:
        Membership.objects.filter(pk=membership.pk).update(last_seen_at=now)
        membership.last_seen_at = now


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.memberships = []
        request.membership = None
        request.business = None
        request.paused_business = None

        if request.user.is_authenticated:
            request.memberships = memberships_of(request.user)
            chosen = _choose(request, request.memberships)
            if chosen is not None and chosen.business.is_active:
                request.membership = chosen
                request.business = chosen.business
            elif chosen is not None:
                request.paused_business = chosen.business

        if request.business is None:
            return self.get_response(request)
        with scope(business=request.business):
            _touch(request.membership)
            return self.get_response(request)
