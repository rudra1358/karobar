"""Our template tags and filters. Load them in a template with {% load core %}.

A *filter* changes a value:  {{ amount|inr }}
A *tag* outputs something:   {% icon "house" %}
"""

from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(name: str, label: str = "") -> str:
    """An icon from the Lucide sprite.

    Without a label the icon is decorative (hidden from screen readers): use it next to
    visible text, which is almost always. With a label, it is announced, for the rare
    icon-only button (close, search).
    """
    href = f"{static('icons/sprite.svg')}#i-{name}"
    if label:
        return format_html(
            '<svg class="icon" role="img" aria-label="{}" focusable="false">'
            '<use href="{}"></use></svg>',
            label,
            href,
        )
    return format_html(
        '<svg class="icon" aria-hidden="true" focusable="false"><use href="{}"></use></svg>',
        href,
    )
