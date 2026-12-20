"""{% can %}: show a button or link only to people whose role allows it.

    {% load access %}
    {% can "team.manage" as can_manage_team %}
    {% if can_manage_team %}<a href="...">Invite someone</a>{% endif %}

Hiding a button is only politeness: the view checks the permission again.
"""

from django import template

from apps.businesses import permissions

register = template.Library()


@register.simple_tag(takes_context=True)
def can(context, code: str) -> bool:
    if code not in permissions.ALL_CODES:
        raise template.TemplateSyntaxError(f"Unknown permission {code!r}")
    request = context.get("request")
    membership = getattr(request, "membership", None)
    return bool(membership and membership.has_perm(code))
