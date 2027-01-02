"""Declared screens (spec 11c rules 7 and 8): list screens and record screens are data, not hand-written pages.

A module declares a ListScreen or RecordScreen, registers it, and renders it with render_list or render_record.
Per-user column choices for list screens are stored in core.GridPreference."""
from dataclasses import dataclass, field

from django.shortcuts import render
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

from .models import GridPreference


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    numeric: bool = False


@dataclass(frozen=True)
class ListScreen:
    key: str
    title: str
    help_key: str
    columns: list = field(default_factory=list)
    default_columns: list = field(default_factory=list)
    # Managed list (spec 11c.9, see lists.py); all optional, a plain list screen leaves them out.
    model: str = ""  # "app.Model" the rows are
    editable: tuple = ()  # column keys edited in place; a column key is also its form field name
    can_add: bool = False  # an add row at the foot
    add_fields: tuple = ()  # form fields of the add row (default: the editable columns)
    order_field: str = ""  # model field that holds the order; shows drag handles and move up / down
    panel_form: str = ""  # dotted path of a form class for a record too large for a row (side panel)
    retire_field: str = ""  # "retired_at" (datetime) or "active" (bool): the row action is Retire / Restore
    can_delete: bool = False  # hard delete where nothing refers to the record
    display: dict = field(default_factory=dict)  # column key -> callable(obj) -> text, for non-attribute cells
    row_url: object = None  # callable(obj) -> url, the link of the first column
    page_size: int = 0  # rows a page (0: one page); the list shows a total and Previous / Next, ?page=N


@dataclass(frozen=True)
class TreeScreen:
    """A tree of groups with leaf records under them (class groups and asset classes; later locations)."""

    key: str
    title: str
    help_key: str
    group_model: str  # "app.Model" of the nodes that have children
    parent_field: str  # self FK of the group model
    group_order_field: str  # order among sibling groups
    leaf_model: str  # "app.Model" of the leaves
    leaf_parent_field: str  # FK of the leaf to its group
    group_editable: tuple = ()  # group fields edited in place
    leaf_editable: tuple = ()  # leaf fields edited in place
    leaf_panel_form: str = ""  # dotted form class of the leaf side panel
    leaf_label: str = "Class"
    group_label: str = "Group"
    impact: object = None  # callable(kind, obj, new_parent_or_None) -> [{"label", "count", "names"}]


@dataclass(frozen=True)
class Panel:
    key: str
    title: str
    template: str
    required: bool = False
    help_key: str = ""


@dataclass(frozen=True)
class RecordScreen:
    key: str
    panels: list = field(default_factory=list)


_SCREENS = {}


def register(screen):
    """Add a screen. ValueError for a duplicate key or a list screen whose defaults are inconsistent."""
    if screen.key in _SCREENS:
        raise ValueError(f"Screen '{screen.key}' is already registered.")
    if isinstance(screen, ListScreen):
        keys = [c.key for c in screen.columns]
        if len(set(keys)) != len(keys):
            raise ValueError(f"Screen '{screen.key}' has a repeated column key.")
        unknown = [k for k in screen.default_columns if k not in keys]
        if unknown:
            raise ValueError(f"Screen '{screen.key}': default column '{unknown[0]}' is not a column.")
        if not keys or not screen.default_columns or screen.default_columns[0] != keys[0]:
            raise ValueError(f"Screen '{screen.key}': default_columns must start with the first column '{keys[:1]}'.")
        managed = screen.editable or screen.can_add or screen.order_field or screen.panel_form or screen.retire_field
        if managed and not screen.model:
            raise ValueError(f"Screen '{screen.key}': editing needs a model.")
        unknown = [k for k in screen.editable if k not in keys]
        if unknown:
            raise ValueError(f"Screen '{screen.key}': editable '{unknown[0]}' is not a column.")
    elif isinstance(screen, RecordScreen):
        panel_keys = [p.key for p in screen.panels]
        if len(set(panel_keys)) != len(panel_keys):
            raise ValueError(f"Screen '{screen.key}' has a repeated panel key.")
    _SCREENS[screen.key] = screen
    return screen


def get(key):
    """The registered screen; KeyError when there is none."""
    return _SCREENS[key]


def registered():
    return list(_SCREENS.values())


def unregister(key):
    """Remove a screen (for tests that register their own)."""
    _SCREENS.pop(key, None)


# ---- list screens: the user's columns ----

def clean_columns(screen, keys):
    """Known keys only, no repeats, in the given order, the screen's first column put first if missing.

    Empty when no known key is left."""
    known = {c.key for c in screen.columns}
    out = []
    for k in keys:
        k = k.strip()
        if k in known and k not in out:
            out.append(k)
    if out and screen.columns[0].key not in out:
        out.insert(0, screen.columns[0].key)
    return out


def user_columns(user, screen):
    """The user's columns for this screen as Column objects (their saved choice, else the defaults)."""
    keys = []
    if getattr(user, "is_authenticated", False):
        pref = GridPreference.objects.filter(user=user, screen_key=screen.key).first()
        if pref:
            keys = clean_columns(screen, pref.columns)
    keys = keys or list(screen.default_columns)
    by_key = {c.key: c for c in screen.columns}
    return [by_key[k] for k in keys]


def save_columns(user, screen, raw):
    """Save a comma-separated list of column keys; an empty result deletes the preference."""
    keys = clean_columns(screen, raw.split(","))
    if not keys:
        GridPreference.objects.filter(user=user, screen_key=screen.key).delete()
        return []
    GridPreference.objects.update_or_create(user=user, screen_key=screen.key, defaults={"columns": keys})
    return keys


def render_list(request, screen, rows, filters_html="", actions=None, empty="Nothing to show.", crumbs=None):
    """Render `sara/list.html`. A row is a dict of column key -> text (or safe HTML) plus `url`."""
    columns = user_columns(request.user, screen)
    chosen = [c.key for c in columns]
    table_rows = [
        {"url": row.get("url", ""), "cells": [{"column": c, "value": row.get(c.key, "")} for c in columns]}
        for row in rows
    ]
    order = chosen + [c.key for c in screen.columns if c.key not in chosen]
    chooser = [
        {"column": next(c for c in screen.columns if c.key == k), "checked": k in chosen, "position": i}
        for i, k in enumerate(order, start=1)
    ]
    return render(request, "sara/list.html", {
        "screen": screen, "columns": columns, "rows": table_rows, "chooser": chooser,
        "filters_html": mark_safe(filters_html), "actions": actions or [], "empty": empty,
        "crumbs": crumbs or [], "crumb_here": screen.title,
    })


# ---- record screens ----

def render_record(request, screen, context, title, badge=None, actions=None, crumbs=None):
    """Render `sara/record.html`: breadcrumb, title with badge, actions, jump list and the panels in order.

    badge is {"label", "tone"} or None; crumbs is a list of (label, url) ahead of the title."""
    panels = []
    for panel in screen.panels:
        html = render_to_string(panel.template, {**context, "panel": panel}, request=request)
        panels.append({"panel": panel, "html": mark_safe(html)})
    return render(request, "sara/record.html", {
        "screen": screen, "panels": panels, "title": title, "badge": badge,
        "actions": actions or [], "crumbs": crumbs or [], "crumb_here": title,
    })
