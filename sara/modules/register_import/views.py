"""Screens of the register import (stage 4a4 brief 5): Upload, Map, Resolve, Preview, Import, Result.

Setup > Import register; every screen needs `register_import.change_importrun` (Coordinator and Admin).
Nothing is written to the register before Import (brief 3); each step can go back.
"""
from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_http_methods

from sara.core import screens
from sara.core.models import AssetClass, ClassGroup, Field, Manufacturer, Site
from sara.core.roles import require_perm
from sara.core.templatetags.shell import badge

from . import importer, mapping as mp, picker, reader
from .models import BARCODE_CHOICES, HeldRow, ImportRun
from .resolve import groups_under
from .screens import RUN_LIST, register_all

register_all()

CHANGE = "register_import.change_importrun"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
STATUS_TONES = {"staged": "attention", "imported": "done", "undone": "neutral"}
MAX_ERRORS_SHOWN = 500
NO_CREATE_CLASS = "You do not have the right to create classes; use an existing class."
NO_CREATE_SUBSYSTEM = "You do not have the right to create subsystems; use an existing subsystem."
NO_ADD_ITEM = "You do not have the right to add list items; use an existing item."
STEP_NAMES = ["Upload", "Map", "Resolve", "Preview", "Import", "Result"]
STEP_INDEX = {"map": 1, "resolve": 2, "preview": 3, "result": 5}


# ---- helpers ----

def _run(pk) -> ImportRun:
    return get_object_or_404(ImportRun.objects.select_related("site", "site__client", "mapping", "user"), pk=pk)


def _data(run) -> bytes:
    with run.file.open("rb") as handle:
        return handle.read()


def _int(value, default=None):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _steps(run, current):
    """The step strip; earlier steps of a staged run link back (each step can go back)."""
    here = STEP_INDEX[current]
    links = {1: reverse("register_import:map", args=[run.pk]), 2: reverse("register_import:resolve", args=[run.pk]),
             3: reverse("register_import:preview", args=[run.pk])}
    staged = run.status == ImportRun.Status.STAGED
    return [{"label": label, "state": "here" if i == here else ("done" if i < here else "todo"),
             "url": links.get(i, "") if staged and i < here else ""} for i, label in enumerate(STEP_NAMES)]


def _page(request, run, step, template, **ctx):
    return render(request, template, {
        "run": run, "steps": _steps(run, step),
        "crumbs": [("Home", "/"), ("Import register", reverse("register_import:list"))],
        "stale": importer.is_stale(run), **ctx})


def _staged_only(run):
    """A redirect to the run's page when it is no longer staged, else None."""
    if run.status != ImportRun.Status.STAGED:
        return redirect("register_import:detail", run.pk)
    return None


# ---- list and upload ----

@require_perm(CHANGE)
def run_list(request):
    rows = []
    for run in ImportRun.objects.select_related("site", "site__client", "user"):
        stale = importer.is_stale(run)
        counts = run.counts or {}
        rows.append({
            "file": run.file_name, "site": str(run.site), "client": run.site.client.name,
            "user": run.user.get_username() if run.user else "",
            "status": badge("Stale" if stale else run.get_status_display(), "attention" if stale else STATUS_TONES[run.status]),
            "assets": counts.get("assets", ""), "skipped": counts.get("skipped", ""),
            "created": run.created_at.strftime("%Y-%m-%d %H:%M"),
            "url": reverse("register_import:detail", args=[run.pk]),
        })
    return screens.render_list(
        request, RUN_LIST, rows, empty="No imports yet. Upload a site's register spreadsheet to start.",
        actions=[{"label": "Upload register", "url": reverse("register_import:new"), "method": "get", "primary": True}],
        crumbs=[("Home", "/")])


@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def run_new(request):
    errors: dict[str, str] = {}
    site_id = request.POST.get("site", "")
    if request.method == "POST":
        site = Site.objects.filter(pk=_int(site_id, 0)).first()
        upload = request.FILES.get("file")
        if site is None:
            errors["site"] = "Choose the site."
        if upload is None:
            errors["file"] = "Choose the register file (.xlsx or .xlsm)."
        if not errors:
            data = upload.read()
            try:
                reader.check_name(upload.name)
                sheets = reader.sheet_names(data)
            except ValidationError as exc:
                errors["file"] = exc.messages[0]
            else:
                run = ImportRun(site=site, file_name=upload.name[:300], sheet_name=sheets[0] if sheets else "",
                                user=request.user)
                run.file.save(get_valid_filename(upload.name), ContentFile(data), save=False)
                run.save()
                return redirect("register_import:map", run.pk)
    return render(request, "register_import/upload.html", {
        "sites": Site.objects.select_related("client").order_by("client__code", "code"),
        "values": {"site": site_id}, "errors": errors,
        "crumbs": [("Home", "/"), ("Import register", reverse("register_import:list"))]})


# ---- map ----

def _read(data, sheet, heading_row):
    try:
        return reader.read(data, sheet, heading_row), ""
    except ValidationError as exc:
        return None, exc.messages[0]


def _pick_mapping(run, data, sheet, chosen):
    """(mapping or None, SheetData or None, error) for the Map screen.

    `chosen` is the mapping picker: a pk, `new`, or empty (the run's mapping, else the client's first saved
    mapping that fits the sheet at its own heading row)."""
    client = run.site.client
    if chosen == "new":
        return None, *_read(data, sheet, run.heading_row)
    if chosen:
        mapping = client.import_mappings.filter(pk=_int(chosen, 0)).first()
        return (mapping, *_read(data, sheet, mapping.heading_row if mapping else run.heading_row))
    if run.mapping_id:
        return (run.mapping, *_read(data, sheet, run.heading_row))
    first = None
    for heading_row in dict.fromkeys([run.heading_row] + [m.heading_row for m in client.import_mappings.all()]):
        sd, _ = _read(data, sheet, heading_row)
        if sd is None:
            continue
        first = first or sd
        found = mp.find_mapping(client, sd.headings)
        if found and found.heading_row == heading_row:
            return found, sd, ""
    return None, first, "" if first else _read(data, sheet, run.heading_row)[1]


@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def run_map(request, pk):
    run = _run(pk)
    if (back := _staged_only(run)):
        return back
    source = request.POST if request.method == "POST" else request.GET
    data = _data(run)
    sheets = reader.sheet_names(data)
    sheet = source.get("sheet") or run.sheet_name
    chosen = source.get("mapping", "")
    explicit_row = _int(source.get("heading_row"))
    mapping, sd, error = _pick_mapping(run, data, sheet, chosen)
    if explicit_row and explicit_row >= 1 and (sd is None or sd.heading_row != explicit_row):
        sd, error = _read(data, sheet, explicit_row)
    heading_row = sd.heading_row if sd is not None else (explicit_row or run.heading_row)
    errors, posted = [], {}
    if request.method == "POST" and request.POST.get("action") == "save" and sd is not None:
        assignments = {}
        for i in range(_int(request.POST.get("n"), 0)):
            heading = request.POST.get(f"heading-{i}", "")
            if heading:
                assignments[heading] = request.POST.get(f"target-{i}", "ignore")
        posted = {"name": request.POST.get("name", ""), "gap_text": request.POST.get("gap_text", ""),
                  "repeated_barcodes": request.POST.get("repeated_barcodes", "blank"),
                  "substitute_column": request.POST.get("substitute_column", ""), "assignments": assignments}
        update = mapping if mapping is not None and mapping.name.lower() == posted["name"].strip().lower() else None
        try:
            saved = mp.save_mapping(
                run.site.client, posted["name"], heading_row, posted["gap_text"], assignments, mapping=update,
                repeated_barcodes=posted["repeated_barcodes"], substitute_column=posted["substitute_column"])
        except ValidationError as exc:
            errors = exc.messages
        else:
            run.mapping, run.sheet_name, run.heading_row = saved, sheet, heading_row
            run.save()
            return redirect("register_import:resolve", run.pk)
    rows = []
    if sd is not None:
        known = posted.get("assignments") or mp.default_assignments(sd.headings, mapping)
        rows = [{"i": i, "heading": h, "samples": reader.samples(sd, h), "target": known.get(h, "ignore")}
                for i, h in enumerate(sd.headings)]
    hide_ignored = source.get("hide_ignored") == "1" if source.get("hide_posted") else True
    ignored_rows = [r for r in rows if r["target"] == "ignore"] if hide_ignored else []
    if hide_ignored:
        rows = [r for r in rows if r["target"] != "ignore"]
    values = {
        "name": posted.get("name", mapping.name if mapping else ""),
        "gap_text": posted.get("gap_text", mapping.gap_text if mapping else "-"),
        "repeated_barcodes": posted.get("repeated_barcodes", mapping.repeated_barcodes if mapping else "blank"),
        "substitute_column": posted.get("substitute_column", mapping.substitute_column if mapping else ""),
    }
    return _page(request, run, "map", "register_import/map.html", sheets=sheets, sheet=sheet, rows=rows, error=error,
                 heading_row=heading_row, mapping=mapping, mappings=run.site.client.import_mappings.all(),
                 targets=mp.target_choices(), errors=errors, values=values,
                 barcode_choices=[(k, v[0], v[1]) for k, v in BARCODE_CHOICES.items()],
                 hide_ignored=hide_ignored, ignored_rows=ignored_rows,
                 total=len(sd.headings) if sd else 0, all_headings=sd.headings if sd else [])


# ---- resolve ----

def _apply_answers(request, run, quiet=False) -> list[str]:
    """Merge the posted answers into run.answers. Returns the messages of the answers that were refused."""
    post, user = request.POST, request.user
    answers = {k: dict(v) for k, v in (run.answers or {}).items()}
    problems = []
    clear = post.get("clear", "")
    if clear:
        bucket, _, key = clear.partition("::")
        answers.get(bucket, {}).pop(key, None)
    for i in range(_int(post.get("n_classes"), 0)):
        key, action, text = post.get(f"c{i}_key", ""), post.get(f"c{i}_action", ""), post.get(f"c{i}_text", "")
        if not key or not action:
            continue
        if action == "use":
            cls = AssetClass.objects.filter(pk=_int(post.get(f"c{i}_class"), 0)).first()
            if cls is None:
                problems.append(f"Choose the class that '{text}' means.")
                continue
            answers.setdefault("classes", {})[key] = {"action": "use", "class_id": cls.pk, "text": text}
        elif action == "create":
            if not user.has_perm("core.add_assetclass"):
                problems.append(NO_CREATE_CLASS)
                continue
            name, group = post.get(f"c{i}_name", "").strip(), _int(post.get(f"c{i}_group"))
            if not name or not group:
                problems.append(f"Give the new class for '{text}' a name and a group.")
                continue
            answers.setdefault("classes", {})[key] = {"action": "create", "name": name, "group_id": group, "text": text}
    for j in range(_int(post.get("n_items"), 0)):
        key, action, text = post.get(f"i{j}_key", ""), post.get(f"i{j}_action", ""), post.get(f"i{j}_text", "")
        if not key or not action:
            continue
        if action == "use":
            value = post.get(f"i{j}_value", "")
            if not value:
                problems.append(f"Choose the item that '{text}' means.")
                continue
            answers.setdefault("list_values", {})[key] = {"action": "use", "value": value, "text": text}
        elif action == "add":
            if not user.has_perm("core.add_valuelistitem"):
                problems.append(NO_ADD_ITEM)
                continue
            answers.setdefault("list_values", {})[key] = {"action": "add", "text": text}
    for q in range(_int(post.get("n_subsystems"), 0)):
        key, action, text = post.get(f"s{q}_key", ""), post.get(f"s{q}_action", ""), post.get(f"s{q}_text", "")
        if not key or not action:
            continue
        if action == "use":
            group = ClassGroup.objects.filter(pk=_int(post.get(f"s{q}_group"), 0), parent__isnull=True).first()
            if group is None:
                problems.append(f"Choose the subsystem that '{text}' means.")
                continue
            answers.setdefault("subsystems", {})[key] = {"action": "use", "group_id": group.pk, "text": text}
        elif action == "create":
            if not user.has_perm("core.add_classgroup"):
                problems.append(NO_CREATE_SUBSYSTEM)
                continue
            answers.setdefault("subsystems", {})[key] = {"action": "create", "name": text.strip(), "text": text}
    count = _int(post.get("n_makes"), 0)
    rows = [(post.get(f"m{k}_key", ""), post.get(f"m{k}_text", ""),
             post.get(f"m{k}_make", "") if post.get(f"m{k}_alias") else "")  # 4a12 C3: only a ticked Is alias counts
            for k in range(count)]
    names = {key: text for key, text, _ in rows}
    chosen = {key: choice[2:] for key, _, choice in rows if choice.startswith("n:")}
    kept = {k: a.get("target_key") for k, a in (answers.get("manufacturers") or {}).items()
            if a.get("action") == "alias_of_new" and k not in names}  # answered on an earlier visit
    chosen.update(kept)
    for key, text, choice in rows:
        if not key or not choice.startswith("n:"):
            continue
        target = choice[2:]
        if target == key or target not in names:
            problems.append(f"'{text}' cannot be an alias of itself.")
        elif target in chosen or key in chosen.values():  # a chain: an alias of a name that is itself an alias
            problems.append(f"'{text}' and '{names.get(target, target)}' form a chain of aliases; "
                            "point both at the one correct name.")
        else:
            answers.setdefault("manufacturers", {})[key] = {
                "action": "alias_of_new", "target_key": target, "target_name": names[target], "text": text}
    for key, text, choice in rows:
        if choice.startswith("n:"):
            continue
        make = Manufacturer.objects.filter(pk=_int(choice, 0)).first()
        if key and make is not None:
            answers.setdefault("manufacturers", {})[key] = {"action": "use", "manufacturer_id": make.pk, "text": text}
    run.answers = answers
    run.save(update_fields=["answers", "updated_at"])
    return [] if quiet else problems


def _answered(run):
    """The answers given so far as lines: clear token, kind, the file's text, what it does."""
    out = []
    for bucket, label in (("subsystems", "Subsystem"), ("classes", "Class"), ("list_values", "List value"),
                          ("manufacturers", "Manufacturer")):
        for key, answer in (run.answers or {}).get(bucket, {}).items():
            text = answer.get("text") or key.partition("|")[2] or key
            action = answer.get("action")
            if bucket == "subsystems":
                group = ClassGroup.objects.filter(pk=answer.get("group_id")).first()
                what = (f"create subsystem '{answer.get('name')}'" if action == "create" else
                        f"use subsystem {group.name}" if group else "use subsystem (gone)")
            elif bucket == "classes" and action == "use":
                cls = AssetClass.objects.filter(pk=answer.get("class_id")).select_related("group").first()
                what = f"use class {cls.group.name} / {cls.name}" if cls else "use class (gone)"
            elif bucket == "classes":
                what = f"create class '{answer.get('name')}'"
            elif bucket == "list_values":
                what = f"use item '{answer.get('value')}'" if action == "use" else "add to the list"
            else:
                make = Manufacturer.objects.filter(pk=answer.get("manufacturer_id")).first()
                what = f"use {make.name}" if make else "use (gone)"
            out.append({"clear": f"{bucket}::{key}", "kind": label, "text": text, "what": what})
    return out


@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def run_resolve(request, pk):
    run = _run(pk)
    if (back := _staged_only(run)):
        return back
    if run.mapping_id is None:
        return redirect("register_import:map", run.pk)
    problems, posted, posted_makes = [], {}, {}
    picking = request.method == "POST" and request.POST.get("pick")
    if request.method == "POST":
        problems = _apply_answers(request, run, quiet=bool(picking))
        if picking:  # no-script "Show classes": keep what was chosen and fill that row's class list
            posted = {k: v for k, v in request.POST.items() if k.endswith(("_action", "_sub", "_class"))}
            posted_makes = {k: v for k, v in request.POST.items() if k.startswith("m") and k.endswith(("_alias", "_make"))}
        elif not problems:
            return redirect("register_import:preview" if request.POST.get("next") else "register_import:resolve", run.pk)
    try:
        _, plan = importer.plan_for(run)
    except ValidationError as exc:
        return _page(request, run, "resolve", "register_import/resolve.html", error=exc.messages[0], plan=None)
    groups = {g.pk: g for g in groups_under(None)}
    groups.update({e["group_id"]: ClassGroup(name=e["name"]) for e in plan.new_subsystems})  # not made yet
    subsystems_all, by_sub = picker.class_map()
    pending_classes = [{
        **entry,
        "picker": picker.picker_context(subsystems_all, by_sub, f"c{i}", _int(posted.get(f"c{i}_sub")) or None,
                                        _int(posted.get(f"c{i}_class")) or None),
        "action": posted.get(f"c{i}_action", ""),
        "groups": [(gid, groups[gid].path(), groups[gid].path().split(" / ")[0]) for gid in entry["group_ids"] if gid in groups],
        "group_roots": list(dict.fromkeys(groups[gid].path().split(" / ")[0] for gid in entry["group_ids"] if gid in groups)),
    } for i, entry in enumerate(plan.pending_classes)]
    pending_items = [{
        **entry, "items": Field.objects.select_related("value_list").get(key=entry["field_key"]).value_list.current_items(),
    } for entry in plan.pending_items]
    return _page(
        request, run, "resolve", "register_import/resolve.html", plan=plan, error="", problems=problems,
        new_makes=_make_rows(plan, run, posted_makes),
        pending_classes=pending_classes, class_map=by_sub, pending_items=pending_items, manufacturers=Manufacturer.objects.order_by("name"),
        can_create_class=request.user.has_perm("core.add_assetclass"),
        class_apply=[("use", "Use class")] + ([("create", "Create class")] if request.user.has_perm("core.add_assetclass") else []),
        item_apply=[("use", "Use item")] + ([("add", "Add to the list")] if request.user.has_perm("core.add_valuelistitem") else []),
        make_apply=[("", "New manufacturer")] + [(m.pk, m.name) for m in Manufacturer.objects.order_by("name")],
        pending_subsystems=plan.pending_subsystems, subsystems=ClassGroup.objects.filter(parent__isnull=True),
        can_create_subsystem=request.user.has_perm("core.add_classgroup"),
        can_add_item=request.user.has_perm("core.add_valuelistitem"), answered=_answered(run))


# ---- preview and import ----

@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def run_preview(request, pk):
    run = _run(pk)
    if (back := _staged_only(run)):
        return back
    if run.mapping_id is None:
        return redirect("register_import:map", run.pk)
    error = ""
    if request.method == "POST":
        run.skip_errors = bool(request.POST.get("skip_errors"))
        run.save(update_fields=["skip_errors", "updated_at"])
        if request.POST.get("action") == "import":
            try:
                importer.run_import(run, user=request.user)
            except ValidationError as exc:
                error = " ".join(exc.messages)
            else:
                messages.success(request, "Import finished.")
                return redirect("register_import:detail", run.pk)
    try:
        _, plan = importer.plan_for(run)
    except ValidationError as exc:
        return _page(request, run, "preview", "register_import/preview.html", error=exc.messages[0], plan=None)
    return _page(
        request, run, "preview", "register_import/preview.html", error=error, plan=plan,
        new_location_paths=[" / ".join(p for p in levels if p) for levels in plan.new_locations[:20]],
        errors_shown=plan.errors[:MAX_ERRORS_SHOWN], errors_more=max(0, len(plan.errors) - MAX_ERRORS_SHOWN))


# ---- result and downloads ----

@require_perm(CHANGE)
def run_detail(request, pk):
    run = _run(pk)
    if run.status == ImportRun.Status.STAGED:
        if importer.is_stale(run):
            return _page(request, run, "map", "register_import/stale.html")
        return redirect("register_import:preview" if run.mapping_id else "register_import:map", run.pk)
    imported = run.status == ImportRun.Status.IMPORTED
    can_undo = imported and importer.can_undo(run)
    return _page(
        request, run, "result", "register_import/result.html", counts=run.counts or {}, can_undo=can_undo,
        undo_refused=imported and not can_undo,
        refused_message=importer.REFUSED_UNDO_HELD if imported and importer._assigned_held(run) else importer.REFUSED_UNDO,
        has_barcode_changes=bool(run.barcode_changes), has_skipped=bool(run.skipped_rows),
        held_now=run.held_rows.filter(state=HeldRow.State.HELD).count() if (run.counts or {}).get("held") else 0,
        assets_url=reverse("assets") + f"?site={run.site_id}")


def _download(blob, name):
    resp = HttpResponse(blob, content_type=XLSX)
    resp["Content-Disposition"] = f'attachment; filename="{get_valid_filename(name)}"'
    return resp


@require_perm(CHANGE)
def run_skipped(request, pk):
    run = _run(pk)
    if run.status == ImportRun.Status.STAGED:
        raise Http404
    return _download(importer.skipped_rows_xlsx(run), f"skipped-rows-{run.pk}.xlsx")


@require_perm(CHANGE)
def run_barcodes(request, pk):
    run = _run(pk)
    if run.status == ImportRun.Status.STAGED:
        raise Http404
    return _download(importer.barcode_changes_xlsx(run), f"barcode-changes-{run.pk}.xlsx")


@require_perm(CHANGE)
@require_http_methods(["POST"])
def run_undo(request, pk):
    run = _run(pk)
    try:
        importer.undo_import(run)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, "Import undone.")
    return redirect("register_import:detail", run.pk)


@require_perm(CHANGE)
@require_http_methods(["POST"])
def run_delete(request, pk):
    run = _run(pk)
    try:
        importer.delete_stale_run(run)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("register_import:detail", run.pk)
    messages.success(request, "Run deleted.")
    return redirect("register_import:list")


# ---- new manufacturers: "Is alias" and the box it opens (4a12 C3) ----

def _squash(text):
    """Spelling compared without case or spaces."""
    return "".join((text or "").lower().split())


def edit_distance(a, b):
    a, b = _squash(a), _squash(b)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def alias_groups(name, others, existing):
    """The alias box of one new manufacturer as [(group label, [(value, text)])]: first the one closest spelling
    among the other new names and the existing makes (new names win a tie), then the other new names, then the
    existing makes. `others` is [(key, name)], `existing` is [(pk, name)]; values are `n:<key>` and `<pk>`."""
    cands = [(f"n:{k}", f"{n} (new in this file)", n) for k, n in others] + [(str(pk), n, n) for pk, n in existing]
    closest = min(cands, key=lambda c: edit_distance(name, c[2]), default=None)
    top = closest[0] if closest else None
    groups = []
    if closest is not None:
        groups.append(("Closest spelling", [(closest[0], closest[1])]))
    new = [(v, t) for v, t, _ in cands if v.startswith("n:") and v != top]
    old = [(v, t) for v, t, _ in cands if not v.startswith("n:") and v != top]
    if new:
        groups.append(("Other new names in this file", new))
    if old:
        groups.append(("Existing manufacturers", old))
    return groups


def _make_rows(plan, run, posted=None):
    """One dict per new manufacturer for the Resolve table: its fields, the grouped alias box, the chosen value and
    whether Is alias shows ticked (a posted tick on a reload, else the answer already given)."""
    posted = posted or {}
    existing = [(m.pk, m.name) for m in Manufacturer.objects.order_by("name")]
    given = (run.answers or {}).get("manufacturers", {})
    rows = []
    for i, m in enumerate(plan.new_manufacturers):
        others = [(o["key"], o["name"]) for o in plan.new_manufacturers if o["key"] != m["key"]]
        answer = given.get(m["key"], {})
        chosen = posted.get(f"m{i}_make") or (f"n:{answer['target_key']}" if answer.get("action") == "alias_of_new" else "")
        rows.append({**m, "groups": alias_groups(m["name"], others, existing), "chosen": chosen,
                     "is_alias": bool(posted.get(f"m{i}_alias")) if posted else bool(answer)})
    return rows
