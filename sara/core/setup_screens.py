"""Declared Setup screens owned by core: severity scales and levels, technicians (stage 4b-1 sections 2.5, 2.6)."""
from django.urls import reverse
from django.utils.html import format_html

from . import screens
from .screens import Column, ListScreen

HELP_SCALES = "severity-scales.using-the-scales-screen"


def _kind(scale):
    return "Preset (read-only)" if scale.is_preset else ("Contract" if scale.contract_id else "Unused copy")


SEVERITY_SCALES = ListScreen(
    key="core.severity_scales", title="Severity scales", help_key=HELP_SCALES,
    columns=[Column("name", "Name"), Column("kind", "Kind"), Column("levels", "Levels"), Column("source", "Copied from")],
    default_columns=["name", "kind", "levels", "source"],
    model="core.SeverityScale", editable=("name",), can_add=True, add_fields=("name", "source_preset"),
    can_delete=True,
    display={
        "kind": _kind,
        "levels": lambda o: format_html('<a href="{}">{} level(s)</a>', reverse("severity_levels", args=[o.pk]),
                                        o.levels.count()),
        "source": lambda o: o.source_preset.name if o.source_preset_id else "",
    },
)

SEVERITY_LEVELS = ListScreen(
    key="core.severity_levels", title="Severity levels", help_key=HELP_SCALES,
    columns=[Column("rank", "Rank", numeric=True), Column("name", "Name"), Column("description", "Description"),
             Column("target_response_hours", "Response (hours)", numeric=True), Column("colour", "Colour")],
    default_columns=["rank", "name", "description", "target_response_hours", "colour"],
    model="core.SeverityLevel", editable=("rank", "name", "description", "target_response_hours", "colour"),
    can_add=True, can_delete=True,
)

TECHNICIANS = ListScreen(
    key="core.technicians", title="Technicians", help_key="technicians.using-the-technicians-screen",
    columns=[Column("initials", "Initials"), Column("name", "Name")], default_columns=["initials", "name"],
    model="core.Technician", editable=("initials", "name"), can_add=True, can_delete=True,
)


def register_all():
    for screen in (SEVERITY_SCALES, SEVERITY_LEVELS, TECHNICIANS):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
