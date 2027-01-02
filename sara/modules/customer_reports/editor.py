"""The editor screens (stage 4a3 brief 5): list, upload, and the template record with its mapping.

Screens follow the shell rules (11c): a list screen and a record screen declared in screens.py. Saves refuse
with the model's own messages (brief 1.4), shown beside the field.
"""
from __future__ import annotations

from dataclasses import replace

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_http_methods

from sara.core import screens
from sara.core.models import Client, Contract, Round, Site
from sara.core.roles import require_perm
from sara.core.templatetags.shell import badge

from . import api, kinds, layout, sources, xlsx
from .errors import FillRefused
from .models import CustomerTemplate, TemplateColumn, TemplateFill, TemplateHeaderCell, check_workbook, read_file
from .screens import TEMPLATE_LIST, TEMPLATE_RECORD, register_all
from .views import SESSION_KEY, XLSX, scope_from

register_all()

CHANGE = "customer_reports.change_customertemplate"
BILLING_VIEW = "billing.view_billingline"
MAP_HELP = "Write one pair per line: SARA value = customer word."


# ---- value map text ----

def parse_value_map(text: str) -> tuple[dict, str]:
    """`SARA value = customer word` per line -> (dict, error text)."""
    out: dict[str, str] = {}
    for n, line in enumerate((text or "").splitlines(), start=1):
        if not line.strip():
            continue
        key, sep, word = line.partition("=")
        if not sep or not key.strip():
            return {}, f"Line {n}: write SARA value = customer word."
        out[key.strip()] = word.strip()
    return out, ""


def value_map_text(value_map) -> str:
    return "\n".join(f"{k} = {v}" for k, v in (value_map or {}).items())


# ---- list and upload ----

@require_perm(CHANGE)
def template_list(request):
    rows = [{
        "name": t.name, "client": t.client.name, "kind": t.get_kind_display(), "sheet": t.sheet_name,
        "version": t.version, "active": badge("Active", "done") if t.active else badge("Inactive", "neutral"),
        "url": reverse("customer_reports:detail", args=[t.pk]),
    } for t in CustomerTemplate.objects.select_related("client").filter(layout_report="").order_by("client__code", "name")]
    return screens.render_list(
        request, TEMPLATE_LIST, rows, empty="No customer templates yet. Upload the customer's file to start.",
        actions=[{"label": "Upload template", "url": reverse("customer_reports:new"), "method": "get", "primary": True}],
        crumbs=[("Home", "/")],
    )


@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def template_new(request):
    errors: dict[str, str] = {}
    values = {k: request.POST.get(k, "") for k in ("client", "name", "kind")}
    if request.method == "POST":
        client = Client.objects.filter(pk=values["client"] or 0).first()
        upload = request.FILES.get("file")
        name = values["name"].strip()
        if client is None:
            errors["client"] = "Choose the client."
        if not name:
            errors["name"] = "Give the template a name."
        elif client and CustomerTemplate.objects.filter(client=client, name=name).exists():
            errors["name"] = f"{client.name} already has a template named '{name}'."
        if values["kind"] not in kinds.KIND_LABELS:
            errors["kind"] = "Choose the kind of report."
        if upload is None:
            errors["file"] = "Choose the customer's .xlsx file."
        if not errors:
            data = upload.read()
            try:
                sheets = check_workbook(data)
            except ValidationError as exc:
                errors.update({k: v[0] for k, v in exc.message_dict.items()})
            else:
                tpl = CustomerTemplate(client=client, name=name, kind=values["kind"], sheet_name=sheets[0] if sheets else "",
                                       first_data_row=2)
                tpl.file.save(get_valid_filename(upload.name), ContentFile(data), save=False)
                try:
                    tpl.save()
                except ValidationError as exc:
                    errors.update({k: v[0] for k, v in exc.message_dict.items()})
                else:
                    messages.success(request, "Template uploaded. Choose the sheet and the first data row, then map the columns.")
                    return redirect("customer_reports:detail", tpl.pk)
    return render(request, "customer_reports/new.html", {
        "clients": Client.objects.order_by("code"), "kinds": kinds.UPLOAD_KINDS, "values": values, "errors": errors,
    })


# ---- record screen ----

def _path_defaults(col=None) -> dict:
    return {"include_site": col.path_include_site if col else True,
            "site_sep": col.path_site_separator if col else "-",
            "level_sep": col.path_level_separator if col else "/",
            "seps": [_sep_values(getattr(col, f"path_separator_{n}", None)) for n in (2, 3, 4)]}


def _sep_values(stored) -> dict:
    """Form values of one per-level separator: NULL = ticked 'Same as level separator'."""
    return {"same": stored is None, "text": stored or ""}


def _join_values(obj=None) -> dict:
    """Form values of the list rules (4a7 brief 1.3): a blank Join with means the default."""
    return {"join": (obj.join_with or "") if obj else "", "skip_blanks": obj.skip_blanks if obj else True,
            "remove_repeats": obj.remove_repeats if obj else True}


def _apply_join(obj, post, prefix: str, key: str) -> None:
    """Read Join with / Skip blanks / Remove repeats from the form. The two ticks are read only when the form
    carries the marker field `<prefix>opts_<key>` (an older form leaves them as stored)."""
    if f"{prefix}opts_{key}" in post:
        obj.join_with = post.get(f"{prefix}join_{key}", "") or None
        obj.skip_blanks = f"{prefix}skip_{key}" in post
        obj.remove_repeats = f"{prefix}rep_{key}" in post
    elif f"{prefix}join_{key}" in post:
        obj.join_with = post.get(f"{prefix}join_{key}", "") or None


def _posted_seps(post, letter) -> list[dict]:
    return [{"same": f"psame{n}_{letter}" in post, "text": post.get(f"psep{n}_{letter}", "")} for n in (2, 3, 4)]


def _column_rows(tpl, cols, posted=None, errors=None):
    """Rows for the columns panel: heading, formula flag, current values (posted ones after a refusal)."""
    existing = {c.letter: c for c in tpl.columns.all()}
    errors = errors or {}
    out = []
    for info in cols:
        letter = info["letter"]
        col = existing.get(letter)
        if posted is not None and not info["formula"]:
            vals = {"source": posted.get(f"src_{letter}", ""), "fixed": posted.get(f"fixed_{letter}", ""),
                    "map": posted.get(f"map_{letter}", ""), "type": posted.get(f"type_{letter}", "text"),
                    "include_site": f"ps_{letter}" in posted, "site_sep": posted.get(f"psep_{letter}", ""),
                    "level_sep": posted.get(f"lsep_{letter}", ""), "seps": _posted_seps(posted, letter),
                    "join": posted.get(f"join_{letter}", ""), "skip_blanks": f"skip_{letter}" in posted,
                    "remove_repeats": f"rep_{letter}" in posted}
        else:
            vals = {"source": col.source_key if col else "", "fixed": col.fixed_text if col else "",
                    "map": value_map_text(col.value_map) if col else "", "type": col.output_type if col else "text",
                    **_path_defaults(col), **_join_values(col)}
        out.append({**info, "values": vals, "errors": errors.get(letter, {}), "combined": len(col.parts) if col and col.parts else 0})
    return out


def _header_rows(tpl, posted=None, errors=None):
    errors = errors or {}
    out = []
    for cell in tpl.header_cells.all():
        key = f"h{cell.pk}"
        if posted is not None:
            vals = {"cell": posted.get(f"hcell_{key}", ""), "source": posted.get(f"hsrc_{key}", ""),
                    "fixed": posted.get(f"hfixed_{key}", ""), "type": posted.get(f"htype_{key}", "text"),
                    "delete": f"hdel_{key}" in posted, "join": posted.get(f"hjoin_{key}", ""),
                    "skip_blanks": f"hskip_{key}" in posted, "remove_repeats": f"hrep_{key}" in posted}
        else:
            vals = {"cell": cell.cell, "source": cell.source_key, "fixed": cell.fixed_text, "type": cell.output_type,
                    "delete": False, **_join_values(cell)}
        out.append({"key": key, "new": False, "values": vals, "errors": errors.get(key, {}),
                    "combined": len(cell.parts) if cell.parts else 0})
    new_vals = ({"cell": posted.get("hcell_new", ""), "source": posted.get("hsrc_new", ""),
                 "fixed": posted.get("hfixed_new", ""), "type": posted.get("htype_new", "text"), "delete": False,
                 "join": posted.get("hjoin_new", ""), "skip_blanks": "hskip_new" in posted,
                 "remove_repeats": "hrep_new" in posted}
                if posted is not None else {"cell": "", "source": "", "fixed": "", "type": "text", "delete": False,
                                            **_join_values()})
    out.append({"key": "new", "new": True, "values": new_vals, "errors": errors.get("new", {})})
    return out


def _grouped(items):
    groups: dict[str, list] = {}
    for key, label, group in items:
        groups.setdefault(group, []).append((key, label))
    return list(groups.items())


def _preview_options(tpl):
    if tpl.kind in kinds.ROUND_KINDS:
        rounds = Round.objects.select_related("site", "contract").filter(
            site__client=tpl.client, status__in=[Round.Status.APPROVED, Round.Status.CLOSED]).order_by("site__code", "period_label")
        out = {"rounds": [(r.pk, str(r)) for r in rounds]}
        if tpl.kind == kinds.SERVICE_SUMMARY:
            out["sites"] = [(s.pk, f"{s.code} {s.name}") for s in Site.objects.filter(client=tpl.client).order_by("code")]
        return out
    return {"sites": [(s.pk, f"{s.code} {s.name}") for s in Site.objects.filter(client=tpl.client).order_by("code")],
            "contracts": [(c.pk, str(c)) for c in Contract.objects.filter(client=tpl.client).order_by("number")]}


def _context(request, tpl, errors=None, posted=None, panel="", panel_errors=None):
    errors = errors or {}
    data = read_file(tpl.file)
    try:
        sheet_names = xlsx.sheet_names(data)
    except Exception:  # a damaged stored file still lets the screen open
        sheet_names = []
    cols = layout.read_columns(data, tpl.sheet_name, tpl.first_data_row) if tpl.sheet_name else []
    return {
        "tpl": tpl, "sheet_names": sheet_names, "kinds": kinds.KIND_CHOICES,
        "summary_values": ({"name": posted.get("name", ""), "sheet": posted.get("sheet_name", ""),
                            "first": posted.get("first_data_row", "")} if panel == "template" else
                           {"name": tpl.name, "sheet": tpl.sheet_name, "first": tpl.first_data_row}),
        "columns": _column_rows(tpl, cols, posted if panel == "columns" else None, errors.get("columns")),
        "heading_row": tpl.first_data_row - 1, "source_groups": _grouped(sources.sources_for(tpl.kind)),
        "header_groups": _grouped(sources.header_sources(tpl.kind)), "output_types": kinds.OUTPUT_TYPES,
        "header_rows": _header_rows(tpl, posted if panel == "headers" else None, errors.get("headers")),
        "errors": errors, "panel_errors": panel_errors or {},
        "other_clients": Client.objects.exclude(pk=tpl.client_id).order_by("code"),
        "preview": _preview_options(tpl), "values": {k: (posted if panel == "preview" and posted else {}).get(k, "") for k in (
            "round", "site", "contract", "group", "building", "status", "priority")},
        "is_defects": tpl.kind == kinds.DEFECTS, "round_kind": tpl.kind in kinds.ROUND_KINDS,
        "kind_label": tpl.get_kind_display(),
        "filter_form": ({"source": posted.get("filter_source", ""), "text": posted.get("filter_values", "")}
                        if panel == "filter" else
                        {"source": tpl.filter_source, "text": "\n".join(tpl.filter_values)}),
        "filter_sources": [] if tpl.kind in kinds.NON_ASSET_KINDS else [
            (k, label) for k, label, _ in sources.sources_for(tpl.kind) if k != "location_path"],
    }


def _actions(tpl):
    return [{"label": "Deactivate" if tpl.active else "Activate",
             "url": reverse("customer_reports:action", args=[tpl.pk, "toggle"]), "method": "post", "primary": False}]


def _render_detail(request, tpl, **kw):
    ctx = _context(request, tpl, **kw)
    screen = TEMPLATE_RECORD
    if tpl.kind in kinds.NON_ASSET_KINDS:  # billing and service summary templates take no row filter (brief 2.5)
        screen = replace(screen, panels=[p for p in screen.panels if p.key != "filter"])
    return screens.render_record(
        request, screen, ctx, tpl.name,
        badge={"label": "Active" if tpl.active else "Inactive", "tone": "done" if tpl.active else "neutral"},
        actions=_actions(tpl), crumbs=[("Home", "/"), ("Customer templates", reverse("customer_reports:list"))],
    )


@require_perm(CHANGE)
def template_detail(request, pk):
    tpl = get_object_or_404(CustomerTemplate.objects.select_related("client"), pk=pk)
    return _render_detail(request, tpl)


def _message_of(exc: ValidationError) -> str:
    return " ".join(exc.messages)


def _save_template_panel(request, tpl):
    post = request.POST
    tpl.name = post.get("name", "").strip()
    tpl.sheet_name = post.get("sheet_name", "")
    try:
        tpl.first_data_row = int(post.get("first_data_row", ""))
    except ValueError:
        return {"first_data_row": "The first data row must be a whole number, 2 or more."}
    errors: dict[str, str] = {}
    if not tpl.name:
        errors["name"] = "Give the template a name."
    elif CustomerTemplate.objects.filter(client=tpl.client, name=tpl.name).exclude(pk=tpl.pk).exists():
        errors["name"] = f"{tpl.client.name} already has a template named '{tpl.name}'."
    if errors:
        return errors
    try:
        tpl.save()
    except ValidationError as exc:
        return {k: v[0] for k, v in exc.message_dict.items()}
    return {}


def _save_columns(request, tpl):
    """All columns checked first; saved only when none is refused. Returns {letter: {field: message}}."""
    cols = layout.read_columns(read_file(tpl.file), tpl.sheet_name, tpl.first_data_row)
    existing = {c.letter: c for c in tpl.columns.all()}
    post = request.POST
    errors: dict[str, dict[str, str]] = {}
    plan: list[tuple[str, TemplateColumn | None, bool]] = []  # (letter, instance, keep)
    for info in cols:
        if info["formula"]:
            continue
        letter = info["letter"]
        col = existing.get(letter) or TemplateColumn(template=tpl, letter=letter)
        col.source_key = post.get(f"src_{letter}", "")
        col.fixed_text = post.get(f"fixed_{letter}", "").strip()
        col.output_type = post.get(f"type_{letter}", "text") or "text"
        col.path_include_site = f"ps_{letter}" in post
        col.path_site_separator = post.get(f"psep_{letter}", "")
        col.path_level_separator = post.get(f"lsep_{letter}", "")
        for n, sep in zip((2, 3, 4), _posted_seps(post, letter)):
            setattr(col, f"path_separator_{n}", None if sep["same"] else sep["text"])
        _apply_join(col, post, "", letter)
        col.value_map, map_error = parse_value_map(post.get(f"map_{letter}", ""))
        row_errors: dict[str, str] = {}
        if map_error:
            row_errors["map"] = map_error
        if col.output_type not in dict(kinds.OUTPUT_TYPES):
            row_errors["type"] = "Choose text, number or date."
        try:
            col.clean()
        except ValidationError as exc:
            names = {"source_key": "source", "fixed_text": "fixed", "value_map": "map", "letter": "source", "output_type": "type"}
            for field, msgs in exc.message_dict.items():
                row_errors.setdefault(names.get(field, "source"), msgs[0])
        if row_errors:
            errors[letter] = row_errors
        blank = (not col.source_key and not col.fixed_text and not col.value_map and col.output_type == "text"
                 and col.parts is None)
        plan.append((letter, col, not blank))
    if errors:
        return errors
    with transaction.atomic():
        for letter, col, keep in plan:
            if keep:
                col.save()
            elif col.pk:
                col.delete()
    return {}


def _save_headers(request, tpl):
    post = request.POST
    errors: dict[str, dict[str, str]] = {}
    plan: list[tuple[TemplateHeaderCell, bool]] = []  # (instance, delete)
    seen: dict[str, str] = {}
    rows = [(f"h{c.pk}", c) for c in tpl.header_cells.all()] + [("new", None)]
    for key, cell in rows:
        if cell is None:
            if not any(post.get(f"{p}_new", "").strip() for p in ("hcell", "hsrc", "hfixed")):
                continue
            cell = TemplateHeaderCell(template=tpl)
        elif f"hdel_{key}" in post:
            plan.append((cell, True))
            continue
        cell.cell = post.get(f"hcell_{key}", "").strip().upper()
        cell.source_key = post.get(f"hsrc_{key}", "")
        cell.fixed_text = post.get(f"hfixed_{key}", "").strip()
        cell.output_type = post.get(f"htype_{key}", "text") or "text"
        _apply_join(cell, post, "h", key)
        row_errors: dict[str, str] = {}
        try:
            cell.clean()
        except ValidationError as exc:
            names = {"cell": "cell", "source_key": "source", "fixed_text": "fixed"}
            for field, msgs in exc.message_dict.items():
                row_errors[names.get(field, "source")] = msgs[0]
        if not row_errors and not cell.source_key and not cell.fixed_text and cell.parts is None:
            row_errors["source"] = "Choose a source or fixed text."
        if not row_errors:
            if cell.cell in seen:
                row_errors["cell"] = f"{cell.cell} is already used on this template."
            seen[cell.cell] = key
        if row_errors:
            errors[key] = row_errors
        plan.append((cell, False))
    if errors:
        return errors
    with transaction.atomic():
        # Free the cell names first so two rows can swap cells in one save.
        for cell, delete in plan:
            if delete:
                cell.delete()
        for cell, delete in plan:
            if not delete and cell.pk:
                TemplateHeaderCell.objects.filter(pk=cell.pk).update(cell=f"~{cell.pk}")
        for cell, delete in plan:
            if not delete:
                cell.save()
    return {}


def _save_filter(request, tpl):
    """Leave out rows (4a5-1b brief 2.5): the model's full_clean refuses; messages go beside the fields."""
    tpl.filter_source = request.POST.get("filter_source", "")
    tpl.filter_values = request.POST.get("filter_values", "").splitlines()
    try:
        tpl.full_clean(validate_unique=False)
        tpl.save()
    except ValidationError as exc:
        return {k: v[0] for k, v in exc.message_dict.items()}
    return {}


def _replace_file(request, tpl):
    upload = request.FILES.get("file")
    if upload is None:
        return "Choose the customer's new .xlsx file."
    sheet = request.POST.get("sheet_name", "").strip() or tpl.sheet_name
    data = upload.read()
    try:  # check before anything is stored, so a refusal leaves no stray file
        names = check_workbook(data)
    except ValidationError as exc:
        return _message_of(exc)
    if sheet not in names:
        return f"The file has no sheet '{sheet}'."
    tpl.sheet_name = sheet
    tpl.file.save(get_valid_filename(upload.name), ContentFile(data), save=False)
    try:
        tpl.save()
    except ValidationError as exc:
        tpl.refresh_from_db()
        return _message_of(exc)
    except Exception:
        tpl.refresh_from_db()
        raise
    return ""


def _copy_to_client(request, tpl):
    target = Client.objects.filter(pk=request.POST.get("client") or 0).exclude(pk=tpl.client_id).first()
    if target is None:
        return None, "Choose another client."
    if CustomerTemplate.objects.filter(client=target, name=tpl.name).exists():
        return None, f"{target.name} already has a template named '{tpl.name}'."
    with transaction.atomic():
        new = CustomerTemplate(client=target, name=tpl.name, kind=tpl.kind, sheet_name=tpl.sheet_name,
                               first_data_row=tpl.first_data_row, active=tpl.active,
                               filter_source=tpl.filter_source, filter_values=list(tpl.filter_values))
        new.file.save(tpl.file.name.rsplit("/", 1)[-1], ContentFile(read_file(tpl.file)), save=False)
        new.save()
        for col in tpl.columns.all():
            TemplateColumn.objects.create(
                template=new, letter=col.letter, source_key=col.source_key, fixed_text=col.fixed_text,
                value_map=col.value_map, output_type=col.output_type, path_include_site=col.path_include_site,
                path_site_separator=col.path_site_separator, path_level_separator=col.path_level_separator,
                path_separator_2=col.path_separator_2, path_separator_3=col.path_separator_3,
                path_separator_4=col.path_separator_4, join_with=col.join_with, skip_blanks=col.skip_blanks,
                parts=col.parts,
                remove_repeats=col.remove_repeats)
        for cell in tpl.header_cells.all():
            TemplateHeaderCell.objects.create(template=new, cell=cell.cell, source_key=cell.source_key,
                                              fixed_text=cell.fixed_text, output_type=cell.output_type,
                                              join_with=cell.join_with, skip_blanks=cell.skip_blanks, parts=cell.parts,
                                              remove_repeats=cell.remove_repeats)
    return new, ""


def _preview(request, tpl):
    """(HttpResponse or None, error text)."""
    if tpl.kind in kinds.BILLING_KINDS and not request.user.has_perm(BILLING_VIEW):
        raise PermissionDenied
    scope = scope_from(tpl.kind, request.POST)
    try:
        blob, report = api.fill(tpl.pk, scope, user=request.user)
    except FillRefused as exc:
        return None, str(exc)
    last = TemplateFill.objects.filter(template=tpl, user=request.user).order_by("-id").first()
    request.session[SESSION_KEY] = last.pk if last else None
    resp = HttpResponse(blob, content_type=XLSX)
    resp["Content-Disposition"] = f'attachment; filename="{get_valid_filename(report["file_name"])}"'
    return resp, ""


@require_perm(CHANGE)
@require_http_methods(["POST"])
def template_action(request, pk, action):
    tpl = get_object_or_404(CustomerTemplate.objects.select_related("client"), pk=pk)
    back = redirect("customer_reports:detail", tpl.pk)
    post = request.POST
    if action == "toggle":
        tpl.active = not tpl.active
        tpl.save()
        messages.success(request, "Template activated." if tpl.active else "Template deactivated.")
        return back
    if action == "template":
        errs = _save_template_panel(request, tpl)
        if errs:
            tpl.refresh_from_db()
            return _render_detail(request, tpl, posted=post.dict(), panel="template", panel_errors={"template": errs})
        messages.success(request, "Template saved.")
        return back
    if action == "columns":
        errs = _save_columns(request, tpl)
        if errs:
            return _render_detail(request, tpl, posted=post.dict(), panel="columns", errors={"columns": errs})
        messages.success(request, "Columns saved.")
        return back
    if action == "headers":
        errs = _save_headers(request, tpl)
        if errs:
            return _render_detail(request, tpl, posted=post.dict(), panel="headers", errors={"headers": errs})
        messages.success(request, "Header cells saved.")
        return back
    if action == "filter":
        if tpl.kind in kinds.NON_ASSET_KINDS:
            raise Http404("Unknown action.")
        errs = _save_filter(request, tpl)
        if errs:
            tpl.refresh_from_db()
            return _render_detail(request, tpl, posted=post.dict(), panel="filter", panel_errors={"filter": errs})
        messages.success(request, "Row filter saved." if tpl.filter_source else "Row filter cleared.")
        return back
    if action == "replace":
        error = _replace_file(request, tpl)
        if error:
            return _render_detail(request, tpl, panel_errors={"replace": error})
        messages.success(request, f"File replaced; this is version {tpl.version}. Mappings are kept by column letter.")
        return back
    if action == "copy":
        new, error = _copy_to_client(request, tpl)
        if new is None:
            return _render_detail(request, tpl, panel_errors={"copy": error})
        messages.success(request, f"Copied to {new.client.name}.")
        return redirect("customer_reports:detail", new.pk)
    if action == "preview":
        resp, error = _preview(request, tpl)
        if resp is None:
            return _render_detail(request, tpl, posted=post.dict(), panel="preview", panel_errors={"preview": error})
        return resp
    raise Http404("Unknown action.")
