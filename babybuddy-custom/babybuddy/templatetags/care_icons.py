"""Small, consistent SVG care icons used by the Control Tower UI."""

from django import template
from django.utils.safestring import mark_safe


register = template.Library()


_ICONS = {
    "feeding": '<path d="M9 3h6v4l2 2v10a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2V9l2-2V3Z"/><path d="M9 12h6M10 3h4"/>',
    "sleep": '<path d="M3 17v-5h18v5M5 12V9a2 2 0 0 1 2-2h4a3 3 0 0 1 3 3v2M3 17v2M21 17v2"/>',
    "diaperchange": '<path d="M4 7h16v10l-4 3H8l-4-3V7Z"/><path d="M4 9c3 2 5 3 8 3s5-1 8-3M8 20l2-5m6 5-2-5"/>',
    "medication": '<rect x="5" y="6" width="14" height="13" rx="2"/><path d="M12 9v6m-3-3h6M8 4h8"/>',
    "timer": '<circle cx="12" cy="13" r="7"/><path d="M12 9v4l3 2M9 3h6M12 3v3"/>',
    "tummytime": '<path d="M5 17c2-5 5-7 9-7 2 0 4 1 5 3l-2 4H5Z"/><path d="M9 10 7 7m7 3 2-3M7 17v2m8-2v2"/>',
    "pumping": '<path d="M8 4h8v5l2 2v7a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2v-7l2-2V4Z"/><path d="M9 13h6M12 4v9M16 6l3-2"/>',
    "height": '<path d="M6 4h12v16H6zM9 7h4m-4 3h2m-2 3h4m-4 3h2"/>',
    "weight": '<path d="M5 19h14l-1-10H6L5 19Z"/><path d="M9 9a3 3 0 0 1 6 0M12 12l2-1"/>',
    "head-circumference": '<circle cx="12" cy="12" r="7"/><path d="M5 12h14M12 5c2 2 2 12 0 14"/>',
    "bmi": '<path d="M7 4h10M8 4v16m8-16v16M8 8h4m-4 4h2m4-4h2m-2 4h2"/>',
    "temperature": '<path d="M10 5a2 2 0 1 1 4 0v8.5a4 4 0 1 1-4 0V5Z"/><path d="M12 10v6"/>',
    "note": '<path d="M6 3h9l3 3v15H6V3Z"/><path d="M15 3v4h4M9 11h6M9 15h6"/>',
}

_ALIASES = {"formula": "feeding", "breast_milk": "feeding", "diaper": "diaperchange"}


@register.simple_tag
def care_icon(name):
    """Render a trusted inline SVG and safely fall back to the timer glyph."""
    normalized = _ALIASES.get(str(name), str(name))
    svg = _ICONS.get(normalized, _ICONS["timer"])
    return mark_safe(
        '<svg class="care-icon care-icon--{}" viewBox="0 0 24 24" aria-hidden="true">{}</svg>'.format(
            normalized, svg
        )
    )
