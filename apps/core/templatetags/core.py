"""Our template tags and filters. Load them in a template with {% load core %}.

A *filter* changes a value:  {{ amount|inr }}
A *tag* outputs something:   {% icon "house" %}
"""

from django import template
from django.conf import settings
from django.templatetags.static import static
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext, ngettext

from apps.core.formatting import format_indian, format_inr, format_phone, format_quantity

register = template.Library()


@register.simple_tag
def product_name() -> str:
    """The product's name from settings, for templates rendered without context processors."""
    return settings.PRODUCT_NAME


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


@register.filter
def inr(value, places: int = 2) -> str:
    """{{ amount|inr }} -> ₹1,25,000.00 ; {{ amount|inr:0 }} -> ₹1,25,000. Empty for None."""
    if value is None or value == "":
        return ""
    return format_inr(value, int(places))


@register.filter
def indian(value, places: int = 0) -> str:
    """{{ quantity|indian:3 }} -> 1,250.500 (Indian grouping, no ₹ sign). Empty for None."""
    if value is None or value == "":
        return ""
    return format_indian(value, int(places))


@register.filter
def qty(value) -> str:
    """{{ level.quantity|qty }} -> 1,250.5 (a stock quantity: no trailing zeros)."""
    if value is None or value == "":
        return ""
    return format_quantity(value)


@register.filter
def gst_rate(value) -> str:
    """{{ line.gst_rate|gst_rate }} -> 18%, 0.25% (no trailing zeros)."""
    from decimal import Decimal

    from apps.gst.models import format_rate

    if value is None or value == "":
        return ""
    return f"{format_rate(Decimal(value))}%"


@register.simple_tag
def field_widget(field):
    """Render a form field's input, linked to its hint and error message for screen readers.

    components/field.html shows the hint with id "<id>-hint" and the error with
    id "<id>-error"; aria-describedby makes screen readers read both with the input.
    """
    described_by = []
    if field.help_text:
        described_by.append(f"{field.auto_id}-hint")
    if field.errors:
        described_by.append(f"{field.auto_id}-error")
    attrs = {"aria-describedby": " ".join(described_by)} if described_by else {}
    if field.errors:
        attrs["aria-invalid"] = "true"
    return field.as_widget(attrs=attrs)


@register.filter
def initials(name: str) -> str:
    """{{ "Meena Shah"|initials }} -> "MS": the account button on small phones."""
    words = (name or "").split()
    return "".join(word[0] for word in words[:2]).upper()


@register.filter
def phone(number) -> str:
    """{{ user.phone|phone }} -> "98123 00050". See formatting.format_phone."""
    return format_phone(number)


@register.filter
def last_active(when) -> str:
    """When someone last used the business, in plain words: "Last active today".

    Not Django's |timesince: it says "0 minutes", and has no Gujarati translation.
    `last_seen_at` is only updated every 5 minutes, so "today" is as exact as it gets.
    """
    if when is None:
        return gettext("Hasn't opened the business yet")
    now = timezone.localtime()
    days = (now.date() - timezone.localtime(when).date()).days
    if days <= 0:
        return gettext("Last active today")
    if days == 1:
        return gettext("Last active yesterday")
    if days < 30:
        return ngettext("Last active %(days)s day ago", "Last active %(days)s days ago", days) % {
            "days": days
        }
    return gettext("Last active on %(date)s") % {
        "date": timezone.localtime(when).strftime("%d/%m/%Y")
    }


@register.filter
def lang_of(text) -> str:
    """{{ item.local_name|lang_of }} -> "gu", "hi" or "": the language of a name, from its
    script, for a lang="" attribute so screen readers read it with the right voice.
    Devanagari is taken as Hindi (the app's only Devanagari language)."""
    for char in str(text or ""):
        if "\u0a80" <= char <= "\u0aff":
            return "gu"
        if "\u0900" <= char <= "\u097f":
            return "hi"
    return ""
