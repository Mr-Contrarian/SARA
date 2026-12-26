"""Template tags of the app shell: rail icons and status badges."""
from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

# Inline SVG paths (no image files, no external requests). Drawn on a 24x24 grid, stroked in CSS.
ICONS = {
    "home": '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>',
    "setup": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    "contracts": '<path d="M6 3h9l4 4v14H6z"/><path d="M14 3v5h5M9 13h7M9 17h5"/>',
    "rounds": '<rect x="3" y="4" width="18" height="17" rx="2"/><path d="M3 9h18M8 2v4M16 2v4M8 14h3"/>',
    "returns": '<path d="M4 14v6h16v-6"/><path d="M12 3v12M7 10l5 5 5-5"/>',
    "quotes": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    "reports": '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
    "admin": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
}
GENERIC = '<circle cx="12" cy="12" r="8"/>'


@register.simple_tag
def icon(key):
    return mark_safe(f'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">{ICONS.get(key, GENERIC)}</svg>')


ROUND_TONES = {"planned": "neutral", "issued": "accent", "returned": "attention", "approved": "done", "closed": "neutral"}
COPY_TONES = {"issued": "accent", "returned": "attention", "imported": "done", "void": "neutral"}


@register.simple_tag
def badge(label, tone="neutral"):
    return format_html('<span class="badge badge-{}">{}</span>', tone, label)
