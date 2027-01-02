"""The Combine... screen (stage 4a7 brief 2.3): the part list of one combined column or header cell, with a preview.

One page per target: a column letter (`B`) or a header cell (`h<id>`). Every button posts the whole form; the
server applies add, remove, move up or down, shows the first three rows of the chosen scope, or saves.
"""
from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from sara.core.roles import require_perm

from . import combine, editor, kinds, layout, rows, sources
from .errors import FillRefused
from .models import CustomerTemplate, TemplateColumn, TemplateHeaderCell, read_file
from .views import scope_from

PREVIEW_ROWS = 3
FIELDS = ("source", "fixed", "before", "after", "join")


def _target(tpl, key: str):
    """(object, is_header, label). A column that has no mapping yet is a new, unsaved TemplateColumn."""
    if key.startswith("h") and key[1:].isdigit():
        cell = get_object_or_404(TemplateHeaderCell, pk=int(key[1:]), template=tpl)
        return cell, True, f"header cell {cell.cell}"
    letters = {c["letter"]: c for c in layout.read_columns(read_file(tpl.file), tpl.sheet_name, tpl.first_data_row)}
    info = letters.get(key)
    if info is None or info["formula"]:
        raise Http404("No such column.")
    col = tpl.columns.filter(letter=key).first() or TemplateColumn(template=tpl, letter=key)
    return col, False, f"column {key} ({info['heading']})"


def _posted_parts(post) -> list[dict]:
    count = int(post.get("count", "0") or 0) if str(post.get("count", "0")).isdigit() else 0
    return [{f: post.get(f"{f}_{i}", "") for f in FIELDS} for i in range(count)]


def _apply_button(parts: list[dict], button: str) -> None:
    kind, _, n = button.partition("_")
    if button == "add":
        parts.append({f: "" for f in FIELDS})
    elif n.isdigit() and int(n) < len(parts):
        i = int(n)
        if kind == "remove":
            del parts[i]
        elif kind == "up" and i > 0:
            parts[i - 1], parts[i] = parts[i], parts[i - 1]
        elif kind == "down" and i < len(parts) - 1:
            parts[i + 1], parts[i] = parts[i], parts[i + 1]


def _preview(tpl, parts, join_with, skip_blanks, is_header, post) -> tuple[list[str], str]:
    """(texts of the first rows, message). The message says why there is nothing to show."""
    scope = scope_from(tpl.kind, post)
    if not scope:
        return [], "Choose a scope to see the first rows."
    leave_out = (tpl.filter_source, tpl.filter_values) if tpl.filter_source else None
    try:
        data = rows.build(tpl.kind, scope, leave_out)
    except FillRefused as exc:
        return [], str(exc)
    if data.client_id != tpl.client_id:
        return [], "The scope belongs to another client than the template."
    cleaned = combine.tidy_parts(parts)
    if is_header:
        return [combine.combined(cleaned, data.header, join_with, skip_blanks)], ""
    return [combine.combined(cleaned, r, join_with, skip_blanks) for r in data.rows[:PREVIEW_ROWS]], ""


def _valid_source(tpl, is_header):
    if is_header:
        keys = sources.header_keys(tpl.kind)
        return lambda key: key in keys
    return lambda key: sources.is_source(tpl.kind, key)


@require_perm(editor.CHANGE)
@require_http_methods(["GET", "POST"])
def template_combine(request, pk, target):
    tpl = get_object_or_404(CustomerTemplate.objects.select_related("client"), pk=pk)
    obj, is_header, label = _target(tpl, target)
    post = request.POST
    error = preview_note = ""
    previews: list[str] = []
    if request.method == "POST":
        parts = _posted_parts(post)
        join_with, skip_blanks = post.get("join_with", ""), "skip_blanks" in post
        button = post.get("do", "preview")
        _apply_button(parts, button)
        if button == "save":
            stored = combine.tidy_parts(parts)
            obj.parts = stored or None
            obj.join_with = join_with or None
            obj.skip_blanks = skip_blanks
            if stored:
                obj.source_key = obj.fixed_text = ""
            try:
                obj.clean()
            except ValidationError as exc:
                error = " ".join(m for msgs in exc.message_dict.values() for m in msgs)
            else:
                if obj.parts is None and not is_header and not obj.pk:
                    return redirect("customer_reports:detail", tpl.pk)
                obj.save()
                messages.success(request, "Combined parts saved." if stored else "The column is no longer combined.")
                return redirect("customer_reports:detail", tpl.pk)
        else:
            message = combine.check_parts(combine.tidy_parts(parts), _valid_source(tpl, is_header)) if parts else ""
            if message and button == "preview":
                error = message
        if not error:
            previews, preview_note = _preview(tpl, parts, join_with or None, skip_blanks, is_header, post)
    else:
        parts = [{f: p.get(f, "") for f in FIELDS} for p in (obj.parts or [])]
        join_with, skip_blanks = obj.join_with or "", obj.skip_blanks
    groups = editor._grouped(sources.header_sources(tpl.kind) if is_header else sources.sources_for(tpl.kind))
    ctx = {
        "tpl": tpl, "label": label, "target": target, "parts": list(enumerate(parts)), "count": len(parts),
        "join_with": join_with, "skip_blanks": skip_blanks, "source_groups": groups, "error": error,
        "previews": previews, "preview_note": preview_note, "preview": editor._preview_options(tpl),
        "values": {k: post.get(k, "") for k in ("round", "site", "contract", "building", "status", "priority", "group")},
        "round_kind": tpl.kind in kinds.ROUND_KINDS, "is_defects": tpl.kind == kinds.DEFECTS,
        "crumbs": [("Home", "/"), ("Customer templates", reverse("customer_reports:list")),
                   (tpl.name, reverse("customer_reports:detail", args=[tpl.pk]))],
    }
    return render(request, "customer_reports/combine.html", ctx)
