"""The layout editor (4a8 A6): one screen for a report layout, reached from the report page (Edit layout).

The 4a7 column rules are reused (source from the same catalogue, heading, output type, join rules, combined parts);
this adds sort, group by and the filters the report offers. Every button posts the whole form; the server applies
add, remove, up or down, shows a preview of the first rows with the report's current filters, or saves. Saving
validates every source against the kind (the model's own `clean`). Reset to default and Save as new report are
separate posts. Admin and Coordinator edit (`change_customertemplate`); only an Admin may pick the internal asset ref.
"""
from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from sara.core.models import Field
from sara.core.roles import require_perm

from . import api, defaults, kinds, rows, sources
from .editor import CHANGE, _apply_join, _join_values
from .errors import FillRefused
from .models import CustomerTemplate, TemplateColumn
from .xlsx import col_letters

PREVIEW_ROWS = 5
COPIED = ("fixed_text", "value_map", "path_include_site", "path_site_separator", "path_level_separator",
          "path_separator_2", "path_separator_3", "path_separator_4", "join_with", "skip_blanks", "remove_repeats", "parts")


def _is_admin(user) -> bool:
    return user.is_superuser or user.groups.filter(name="Admin").exists()


def _stored(layout) -> list[dict]:
    return [{"id": str(c.pk), "source": c.source_key, "heading": c.heading, "type": c.output_type,
             "parts": len(c.parts) if c.parts else 0, **_join_values(c)} for c in api.ordered_columns(layout)]


def _posted(post) -> list[dict]:
    count = int(post.get("count", "0")) if post.get("count", "0").isdigit() else 0
    return [{"id": post.get(f"id_{i}", ""), "source": post.get(f"src_{i}", ""), "heading": post.get(f"head_{i}", ""),
             "type": post.get(f"type_{i}", "text"), "parts": int(post.get(f"np_{i}", "0") or 0),
             "join": post.get(f"join_{i}", ""), "skip_blanks": f"skip_{i}" in post, "remove_repeats": f"rep_{i}" in post}
            for i in range(count)]


def _apply_button(cols: list[dict], button: str) -> None:
    kind, _, n = button.partition("_")
    if button == "add":
        cols.append({"id": "", "source": "", "heading": "", "type": "text", "parts": 0, "join": "",
                     "skip_blanks": True, "remove_repeats": True})
    elif n.isdigit() and int(n) < len(cols):
        i = int(n)
        if kind == "remove":
            del cols[i]
        elif kind == "up" and i > 0:
            cols[i - 1], cols[i] = cols[i], cols[i - 1]
        elif kind == "down" and i < len(cols) - 1:
            cols[i + 1], cols[i] = cols[i], cols[i + 1]


def _settings(layout, post=None) -> dict:
    if post is None:
        sort = list(layout.sort or [])
        return {"name": layout.name, "sort": [(sort[i]["source"], bool(sort[i].get("desc"))) if i < len(sort) else ("", False)
                                              for i in range(kinds.MAX_SORT)],
                "group_by": layout.group_by, "filters": list(layout.offered_filters or [])}
    return {"name": post.get("name", layout.name),
            "sort": [(post.get(f"sort_{i}", ""), f"desc_{i}" in post) for i in range(kinds.MAX_SORT)],
            "group_by": post.get("group_by", ""), "filters": post.getlist("filters")}


def _filter_choices(layout) -> list[tuple[str, str]]:
    out = list(kinds.LAYOUT_FILTERS[layout.layout_report])
    if layout.layout_report in (kinds.ASSET_REGISTER, kinds.ASSET_LOOKUP, kinds.DEFECTS):
        out += [(f"field:{f.key}", f.label) for f in Field.objects.filter(active=True, value_list__isnull=False).order_by("order", "key")]
    return out


def _groups(items):
    groups: dict[str, list] = {}
    for key, label, group in items:
        groups.setdefault(group, []).append((key, label))
    return list(groups.items())


def _scope_query(request) -> str:
    return request.GET.urlencode() or request.POST.get("q", "")


def _preview(layout, post_or_get, cols, admin) -> tuple[dict | None, str]:
    """The first rows of the report as this (unsaved) layout would show them, for the report's current filters."""
    from . import render as render_mod

    q = post_or_get
    try:
        if layout.layout_report == kinds.ASSET_REGISTER:
            from sara.core import asset_filters
            site = int(q.get("site", "") or 0)
            if not site:
                return None, "Choose a site on the report page to see the first rows."
            levels = [v for v in (q.get(f"l{n}", "") for n in (1, 2, 3, 4)) if v]
            found = api.register_rows(site, levels=levels, group_id=int(q.get("group", "") or 0) or None,
                                      status=q.get("status", ""), asset_filters=asset_filters.parse(q))
        elif layout.layout_report == kinds.DEFECTS:
            site = int(q.get("site", "") or 0)
            if not site:
                return None, "Choose a site on the report page to see the first rows."
            found = api.defect_rows(site)
        elif layout.layout_report == kinds.SERVICE_SUMMARY:
            found = api.service_summary_rows(layout.client_id)
        else:
            return None, "The preview of this report is on its page: save, then open the report."
    except (FillRefused, ValueError) as exc:
        return None, str(exc)
    section = render_mod.build_section(layout, cols, found[:200])
    section["rows"] = section["rows"][:PREVIEW_ROWS]
    return section, ""


def _build(layout, cols, settings, admin, source=None):
    """(unsaved layout, column objects, errors). Nothing is saved here."""
    errors: dict[str, str] = {}
    layout.name = settings["name"].strip()
    layout.sort = [{"source": s, **({"desc": True} if d else {})} for s, d in settings["sort"] if s]
    layout.group_by = settings["group_by"]
    layout.offered_filters = settings["filters"]
    if not layout.name:
        errors["name"] = "Give the report a name."
    elif CustomerTemplate.objects.filter(client_id=layout.client_id, name=layout.name).exclude(pk=layout.pk).exists():
        errors["name"] = f"This client already has a report or template called '{layout.name}'."
    try:
        layout.full_clean(validate_unique=False)
    except ValidationError as exc:
        errors.update({k: v[0] for k, v in exc.message_dict.items()})
    old = {str(c.pk): c for c in (source or layout).columns.all()}  # a copy reads the parts of the columns it was made from
    objects = []
    for n, c in enumerate(cols, start=1):
        base = old.get(c["id"])
        col = TemplateColumn(template=layout, letter=col_letters(n), source_key=c["source"], heading=c["heading"].strip(),
                             output_type=c["type"] or "text")
        if base:
            for name in COPIED:
                setattr(col, name, getattr(base, name))
        col.join_with = c["join"] or None
        col.skip_blanks, col.remove_repeats = c["skip_blanks"], c["remove_repeats"]
        if c["source"] == "asset_ref" and not admin and not (base and base.source_key == "asset_ref"):
            errors[f"col_{n - 1}"] = "Only an Admin may add the internal asset ref."
        elif col.parts is None and not col.source_key and not col.fixed_text:
            errors[f"col_{n - 1}"] = "Choose a source."
        else:
            try:
                col.clean()
            except ValidationError as exc:
                errors[f"col_{n - 1}"] = next(iter(exc.message_dict.values()))[0]
        objects.append(col)
    if not objects:
        errors["columns"] = "A layout needs at least one column."
    return objects, errors


@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def layout_edit(request, pk):
    layout = get_object_or_404(CustomerTemplate.objects.select_related("client"), pk=pk, layout_report__gt="")
    admin = _is_admin(request.user)
    posted = request.method == "POST"
    errors: dict[str, str] = {}
    preview, preview_note = None, ""
    back = request.POST.get("q", "") if posted else request.GET.get("q", "")
    if posted:
        cols = _posted(request.POST)
        settings = _settings(layout, request.POST)
        button = request.POST.get("do", "")
        if button == "reset":
            api.reset_layout(layout.pk)
            messages.success(request, "Layout reset to the default.")
            return _again(layout, back)
        if button == "save_as":
            name = request.POST.get("new_name", "")
            try:
                new = api.save_as_new(layout.pk, name)
            except FillRefused as exc:
                errors["new_name"] = str(exc)
            else:
                _save(new, cols, {**settings, "name": name.strip()}, admin, errors, source=layout)
                if not errors:
                    messages.success(request, f"Saved as the new report '{new.name}'.")
                    return redirect("customer_reports:layout", new.pk)
                new.delete()
        elif button in ("save", "preview"):
            objects, errors = _build(layout, cols, settings, admin)
            if button == "save" and not errors:
                _write(layout, objects)
                messages.success(request, "Layout saved.")
                return _again(layout, back)
            if button == "preview" and not errors:
                preview, preview_note = _preview(layout, _q(back, request), api.columns_from(layout, objects, admin=admin), admin)
        else:
            _apply_button(cols, button)
    else:
        cols, settings = _stored(layout), _settings(layout)
    for i, c in enumerate(cols):
        c["error"] = errors.get(f"col_{i}", "")
    source_list = api.layout_sources(layout.layout_report, admin=admin)
    return render(request, "customer_reports/layout_edit.html", {
        "layout": layout, "cols": list(enumerate(cols)), "count": len(cols), "errors": errors, "settings": settings,
        "source_groups": _groups(source_list), "sort_sources": [(k, label) for k, label, _ in source_list],
        "filter_choices": _filter_choices(layout), "output_types": kinds.OUTPUT_TYPES, "preview": preview,
        "preview_note": preview_note, "q": back, "label": kinds.LAYOUT_REPORT_LABELS[layout.layout_report],
        "is_default": layout.is_default,
        "report_url": _report_url(layout, back),
    })


def _q(back: str, request):
    from django.http import QueryDict

    return QueryDict(back)


def _again(layout, back: str):
    from urllib.parse import urlencode

    url = reverse("customer_reports:layout", args=[layout.pk])
    return redirect(f"{url}?{urlencode({'q': back})}" if back else url)


def _report_url(layout, back: str) -> str:
    base = {kinds.ASSET_REGISTER: "reports:asset_register", kinds.DEFECTS: "reports:defects",
            kinds.SERVICE_SUMMARY: "reports:service_summary", kinds.ASSURANCE: "reports:assurance"}.get(layout.layout_report)
    if not base:
        return ""
    try:
        url = reverse(base)
    except Exception:
        return ""
    return f"{url}?{back}" if back else url


def _write(layout, objects) -> None:
    with transaction.atomic():
        layout.save()
        layout.columns.all().delete()
        TemplateColumn.objects.bulk_create(objects)


def _save(layout, cols, settings, admin, errors, source=None) -> None:
    objects, found = _build(layout, cols, settings, admin, source)
    errors.update(found)
    if not found:
        _write(layout, objects)
