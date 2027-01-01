"""Screens of the completed workbook import and the work order numbers import (stage 4a5-1 brief 2.5, 3, 7).

Both hang off a round. The uploaded file waits in a temporary file named by a token in the page address;
nothing is written to SARA until the last step (Save numbers, Stage return).
"""
from __future__ import annotations

import re
import uuid

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from sara.core import fields as core_fields
from sara.core.models import Field
from sara.core.roles import require_perm

import sara.modules.register_import.api as reader
import sara.modules.returns.api as returns_api
import sara.modules.rounds.api as rounds_api
import sara.modules.work_order_rules.api as rules_api

from . import importer
from .models import CompletedColumn, CompletedMapping, CompletedValueMap

CHANGE = "completed_import.change_completedmapping"
TOKEN = re.compile(r"^[0-9a-f]{32}$")
IGNORE = ""


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _round(round_id):
    try:
        return rounds_api.round_info(round_id)
    except Exception as exc:  # Round.DoesNotExist, without importing core's model for one lookup
        raise Http404("No such round.") from exc


def _path(token):
    return f"completed_import/tmp/{token}.xlsx"


def _store(request, upload):
    token = uuid.uuid4().hex
    default_storage.save(_path(token), ContentFile(upload.read()))
    request.session[f"ci:{token}"] = upload.name
    return token


def _load(request, token):
    name = request.session.get(f"ci:{token}")
    if not TOKEN.match(token or "") or not name or not default_storage.exists(_path(token)):
        return None, ""
    with default_storage.open(_path(token), "rb") as handle:
        return handle.read(), name


def _drop(request, token):
    if TOKEN.match(token or ""):
        default_storage.delete(_path(token))
    request.session.pop(f"ci:{token}", None)


def _crumbs(rnd, here):
    return {"crumbs": [("Home", "/"), ("Rounds", reverse("rounds:round_list")),
                       (rnd["label"], reverse("rounds:round_detail", args=[rnd["id"]]))], "crumb_here": here}


def _sheets(data, requested):
    """Every sheet name, and the one to show: the requested sheet if it exists, else the first."""
    sheets = reader.sheet_names(data)
    return sheets, requested if requested in sheets else sheets[0]


def _upload_step(request, rnd, template, here, extra=None):
    """Shared upload form: returns a redirect on success, else the page."""
    error = ""
    if request.method == "POST" and request.POST.get("action") == "upload":
        upload = request.FILES.get("file")
        if upload is None:
            error = "Choose the workbook file (.xlsx or .xlsm)."
        else:
            try:
                reader.check_name(upload.name)
                reader.sheet_names(upload.read())
                upload.seek(0)
            except ValidationError as exc:
                error = exc.messages[0]
            else:
                return redirect(f"{request.path}?t={_store(request, upload)}")
    return render(request, template, {"rnd": rnd, "step": "upload", "error": error, **(extra or {}),
                                      **_crumbs(rnd, here)})


# ---- work order numbers (2.5) --------------------------------------------------------------------

@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def import_numbers(request, round_id):
    rnd = _round(round_id)
    if rounds_api.numbers_locked(round_id):
        return render(request, "completed_import/numbers.html", {
            "rnd": rnd, "step": "locked", "errors": [rules_api.LOCKED_MESSAGE], **_crumbs(rnd, "Import numbers")})
    token = request.GET.get("t", "")
    data, name = _load(request, token)
    if data is None:
        return _upload_step(request, rnd, "completed_import/numbers.html", "Import numbers")
    src = request.POST if request.method == "POST" else request.GET
    heading_row = _int(src.get("heading_row"), 1) or 1
    errors, sheet_data = [], None
    sheets, sheet = _sheets(data, src.get("sheet", ""))
    try:
        sheet_data = reader.read(data, sheet, heading_row)
    except ValidationError as exc:
        errors = exc.messages
    cols = {k: src.get(k, "") for k in ("subsystem", "frequency", "client", "contractor")}
    ctx = {"rnd": rnd, "step": "map", "token": token, "name": name, "sheets": sheets, "sheet": sheet,
           "heading_row": heading_row, "headings": sheet_data.headings if sheet_data else [], "cols": cols,
           "errors": errors, **_crumbs(rnd, "Import numbers")}
    action = request.POST.get("action") if request.method == "POST" else ""
    if sheet_data is not None and action in ("preview", "save"):
        if not (cols["subsystem"] and cols["frequency"] and cols["client"]):
            ctx["errors"] = ["Choose the subsystem, frequency and client WO columns."]
        else:
            changes, lines, problems, notes = importer.read_numbers(
                sheet_data, cols, rules_api.round_number_rows(round_id))
            ctx.update(lines=lines, problems=problems, notes=notes, changes=len(changes), previewed=True)
            if action == "save" and not problems:
                try:
                    done = rules_api.set_round_numbers(round_id, changes, request.user)
                except ValidationError as exc:
                    ctx["errors"] = exc.messages
                else:
                    _drop(request, token)
                    messages.success(request, f"Saved {done} change(s).")
                    return redirect("rounds:round_detail", round_id=round_id)
    return render(request, "completed_import/numbers.html", ctx)


# ---- completed workbook (3) ----------------------------------------------------------------------

ROUND_RESULT_KEYS = (
    "result", "tech_initials", "date_serviced", "tech_notes", "defect_description", "defect_severity",
    "defect_category", "defect_material", "defect_labour", "defect_plant", "defect_needs_inspection")
ROUND_GROUP = "Round results"
REGISTER_GROUP = "Register details (compared, changes need your accept)"


def _labels():
    """{key: label} of every column key a heading can fill: the copy's core labels, else the active field's."""
    labels = {f.key: f.label for f in Field.objects.filter(active=True)}
    return {key: rounds_api.core_label(key) or labels.get(key) or key for key in rounds_api.column_keys()}


def _targets():
    """[(group label, [(value, label)])]: round results first, then the register details (brief 3.1). The Ignore
    choice is offered apart, first in every select."""
    labels = _labels()
    is_result = lambda k: k in ROUND_RESULT_KEYS or "work_order" in k  # noqa: E731
    results = [(k, labels[k]) for k in ROUND_RESULT_KEYS if k in labels]
    results += [(k, v) for k, v in labels.items() if "work_order" in k and k not in ROUND_RESULT_KEYS]
    register = [(k, v) for k, v in labels.items() if not is_result(k)]
    return [(ROUND_GROUP, results), (REGISTER_GROUP, register)]


def _prepick(headings):
    """{heading: key} for a new mapping: a heading whose text equals a target's label (trimmed, case-blind) or key
    picks it. A key is taken once; anything else stays Ignore."""
    by_text = {}
    for key, label in _labels().items():
        by_text.setdefault(label.strip().lower(), key)
        by_text.setdefault(key.lower(), key)
    out, used = {}, set()
    for h in headings:
        key = by_text.get(h.strip().lower())
        if key and key not in used:
            out[h] = key
            used.add(key)
    return out


def _saved_mapping(client_id, headings):
    """The client's first saved mapping whose every mapped heading is in the file (exact text)."""
    for mapping in CompletedMapping.objects.filter(client_id=client_id).prefetch_related("columns", "value_maps"):
        mapped = [c.heading for c in mapping.columns.all() if c.target]
        if mapped and all(h in headings for h in mapped):
            return mapping
    return None


def _save_mapping(client_id, name, heading_row, column_keys, headings, value_map_rows):
    mapping, _ = CompletedMapping.objects.update_or_create(
        client_id=client_id, name=name, defaults={"heading_row": heading_row})
    mapping.columns.all().delete()
    mapping.value_maps.all().delete()
    for h in headings:
        CompletedColumn.objects.create(mapping=mapping, heading=h, target=column_keys.get(h, ""))
    for key, source, target in value_map_rows:
        CompletedValueMap.objects.create(mapping=mapping, column_key=key, source=source, target=target)


@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def import_completed(request, round_id):
    rnd = _round(round_id)
    copies = rounds_api.round_copies(round_id)
    here = "Import a completed workbook"
    if not copies:
        return render(request, "completed_import/completed.html", {
            "rnd": rnd, "step": "refused", "errors": [importer.NO_COPY], **_crumbs(rnd, here)})
    if len(copies) != 1:
        return render(request, "completed_import/completed.html", {
            "rnd": rnd, "step": "refused", "errors": [importer.ONE_COPY], **_crumbs(rnd, here)})
    copy = copies[0]
    token = request.GET.get("t", "")
    data, name = _load(request, token)
    if data is None:
        return _upload_step(request, rnd, "completed_import/completed.html", here)
    post = request.method == "POST"
    src = request.POST if post else request.GET
    heading_row = _int(src.get("heading_row"), 1) or 1
    errors, sheet_data = [], None
    sheets, sheet = _sheets(data, src.get("sheet", ""))
    try:
        sheet_data = reader.read(data, sheet, heading_row)
    except ValidationError as exc:
        errors = exc.messages
    headings = sheet_data.headings if sheet_data else []
    saved = None
    column_keys, value_map = {}, {}
    if post and src.get("form") == "map":
        for i, h in enumerate(headings):
            target = src.get(f"target-{i}", "")
            if target:
                column_keys[h] = target
        i = 0
        while f"vsrc-{i}" in src:
            if src.get(f"vtarget-{i}"):
                value_map[src[f"vsrc-{i}"].strip().lower()] = src[f"vtarget-{i}"]
            i += 1
    elif sheet_data is not None:
        saved = _saved_mapping(rnd["client_id"], headings)
        if saved:
            column_keys = {c.heading: c.target for c in saved.columns.all() if c.target and c.heading in headings}
            value_map = {v.source.lower(): v.target for v in saved.value_maps.all() if v.column_key == "result"}
            ref = core_fields.field_for_role("site_ref")
            if ref and saved.site_ref_heading in headings and ref.key not in column_keys.values():
                column_keys.setdefault(saved.site_ref_heading, ref.key)  # a mapping saved before 4a5-2
        else:
            column_keys = _prepick(headings)
    result_heading = next((h for h, k in column_keys.items() if k == "result"), None)
    values = importer.distinct_values(sheet_data, result_heading) if sheet_data and result_heading else []
    hide_ignored = src.get("hide_ignored") == "1" if src.get("hide_posted") else True
    all_rows = [{"i": i, "heading": h, "target": column_keys.get(h, ""), "samples": ", ".join(_samples(sheet_data, h))}
                for i, h in enumerate(headings)]
    site_ref = core_fields.field_for_role("site_ref")
    ctx = {
        "rnd": rnd, "step": "map", "token": token, "name": name, "sheets": sheets, "sheet": sheet,
        "heading_row": heading_row, "errors": errors, "saved": saved,
        "service_date": src.get("service_date", ""), "default_initials": src.get("default_initials", ""),
        "save_as": src.get("save_as", ""), "targets": _targets(), "hide_ignored": hide_ignored,
        "site_ref_key": site_ref.key if site_ref else "", "site_ref_label": site_ref.label if site_ref else "",
        "rows": [r for r in all_rows if r["target"] or not hide_ignored],
        "ignored_rows": [r for r in all_rows if not r["target"]] if hide_ignored else [],
        "values": [{"i": i, "source": v, "target": value_map.get(v.lower(), "")} for i, v in enumerate(values)],
        "results": returns_api.result_values(), "headings": headings, **_crumbs(rnd, here),
    }
    action = src.get("action") if post else ""
    if sheet_data is not None and action in ("preview", "stage"):
        try:
            rows, summary = importer.build_rows(
                sheet_data, column_keys=column_keys, site_ref_heading="", value_map=value_map,
                service_date=src.get("service_date", ""), default_initials=src.get("default_initials", ""),
                site_id=rnd["site_id"], copy_asset_ids=rounds_api.copy_asset_ids(copy["id"]))
        except ValidationError as exc:
            ctx["errors"] = exc.messages
        else:
            ctx.update(summary=summary, previewed=True)
            if action == "stage":
                try:
                    return_id = returns_api.stage_rows(copy["id"], rows, data, request.user, name)
                except ValidationError as exc:
                    ctx["errors"] = exc.messages
                else:
                    if src.get("save_as", "").strip():
                        _save_mapping(
                            rnd["client_id"], src["save_as"].strip(), heading_row, column_keys,
                            headings, [("result", v["source"], value_map[v["source"].lower()]) for v in ctx["values"]])
                    _drop(request, token)
                    messages.success(request, "The completed workbook is staged for review.")
                    return redirect("returns:return_detail", return_id)
    return render(request, "completed_import/completed.html", ctx)


def _samples(sheet_data, heading):
    if sheet_data is None:
        return []
    out = []
    for row in sheet_data.rows:
        value = row.cells.get(heading)
        if value and value not in out:
            out.append(value)
            if len(out) == 3:
                break
    return out
