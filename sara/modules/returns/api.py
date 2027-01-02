"""Public interface of Return Review (stage 3b-2).

Staging writes only ReturnRow and ReturnException; approval alone writes the register, results and
defects (brief 3.5). Every function that writes runs inside `audit.acting_user`, so calls outside a
request record the user (clarification 1).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from sara.core.filenames import safe_name

import sara.modules.rounds.api as rounds_api
import sara.modules.work_order_rules.api as rules_api

from sara.core import capture, defects as core_defects, fields as core_fields
from sara.core.audit import acting, acting_user, snapshot, write_created
from sara.core.models import (
    Asset, AuditEntry, Field, Frequency, Location, Manufacturer, ManufacturerAlias, Round, SeverityLevel, Technician, Defect,
)

from . import evaluate as ev_mod
from . import events
from . import reader
from .counts import service_counts  # noqa: F401 - public, see counts.py
from .models import Return, ReturnException, ReturnRow, ResultWorkOrder, RoundResult


def result_values() -> list[str]:
    """The result values of spec 7.3, in dropdown order."""
    return [value for value, _ in RoundResult.Result.choices]


def delete_site_results(site_id: int) -> int:
    """Delete a site's work orders, results and returns, children first (nothing cascades into evidence).

    For a demo reset or a datafix; returns the number of results removed.
    """
    ResultWorkOrder.objects.filter(result__round__site_id=site_id).delete()
    count = RoundResult.objects.filter(round__site_id=site_id).count()
    RoundResult.objects.filter(round__site_id=site_id).delete()
    Return.objects.filter(copy__round__site_id=site_id).delete()
    return count


# -- upload and staging ------------------------------------------------------------------------
def stage_return(copy_id: int, data: bytes, user, file_name: str = "") -> int:
    """Check and stage a returned workbook. Refuses with ValidationError (nothing stored).

    `file_name` is the uploaded file's name (kept to name the marked workbook of a send back).
    """
    info = rounds_api.copy_info(copy_id)
    _wb, _meta, sheets = reader.check_workbook(copy_id, info, data)
    if Return.objects.filter(copy_id=copy_id, status=Return.Status.STAGED).exists():
        raise ValidationError(f"Copy {info['copy_number']} already has a return waiting for review. Reject it first.")
    with acting_user(user), transaction.atomic():
        ret = Return(copy_id=copy_id, uploaded_by=user, original_name=file_name[:255])
        ret.file.save(f"return_{info['site_code']}_copy{info['copy_number']}.xlsx", ContentFile(data), save=False)
        ret.save()
        rounds_api.set_copy_status(copy_id, "returned")
        _store_rows(ret, copy_id, sheets)
        _refresh(ret)
        ret.checked_at = timezone.now()
        ret.save()
    return ret.pk


SEND_BACK_REFUSED = "Send back works only for SARA's own workbooks."
UNKNOWN_SHEET = "Unknown"


def stage_rows(copy_id: int, rows: list[dict], data: bytes, user, file_name: str = "") -> int:
    """Stage rows read from a contractor's completed workbook as a Return (stage 4a5-1 brief 3.7, 7.2, 7.3).

    Each row is {"number": sheet row number, "ref": the SARA asset ref of the matched asset or "",
    "cells": {column key: text}}; the cells hold every mapped key (blank text for an empty cell), so the
    mapped keys are known. Refuses like `stage_return` (nothing stored). `data` is the uploaded file."""
    info = rounds_api.copy_info(copy_id)
    if info["status"] == "void":
        raise ValidationError("This copy is void.")
    if info["status"] == "imported":
        raise ValidationError("This copy is already imported.")
    if Return.objects.filter(copy_id=copy_id, status=Return.Status.STAGED).exists():
        raise ValidationError(f"Copy {info['copy_number']} already has a return waiting for review. Reject it first.")
    keys: list[str] = []
    for row in rows:
        keys += [k for k in row["cells"] if k not in keys]
    with acting_user(user), transaction.atomic():
        ret = Return(copy_id=copy_id, uploaded_by=user, original_name=file_name[:255],
                     source=Return.Source.COMPLETED, sheet_keys=keys)
        ret.file.save(f"completed_{info['site_code']}_copy{info['copy_number']}.xlsx", ContentFile(data), save=False)
        ret.save()
        rounds_api.set_copy_status(copy_id, "returned")
        _store_completed_rows(ret, copy_id, rows, keys)
        _refresh(ret)
        ret.checked_at = timezone.now()
        ret.save()
    return ret.pk


def _store_completed_rows(ret, copy_id, rows, keys):
    texts = ev_mod.AssetTexts()
    site_ref = core_fields.field_for_role("site_ref")
    compared = [k for k in keys if k not in rounds_api.ENTRY_KEYS and k != "subsystem"
                and k != getattr(site_ref, "key", None)]
    on_copy = {a.asset_ref: a for a in Asset.objects.filter(pk__in=rounds_api.copy_asset_ids(copy_id)).select_related(
        "location", "asset_class", "parent")}
    seen, made = set(), []
    others = {}  # refs not on the copy, looked up once
    missing = {item["ref"] for item in rows if item["ref"] and item["ref"] not in on_copy}
    if missing:
        others = {a.asset_ref: a for a in Asset.objects.filter(asset_ref__in=missing).select_related("asset_class")}
    for item in rows:
        cells = {k: v.strip() for k, v in item["cells"].items() if v and v.strip()}
        ref = item["ref"]
        asset = on_copy.get(ref) if ref else None
        sheet = ""
        if ref:
            owner = asset or others.get(ref)
            if owner is not None:
                sheet = texts.root_title(owner.asset_class)
        if not sheet and cells.get("subsystem"):
            sheet = reader.sheet_title(cells["subsystem"])
        if ref:
            ok = True
            if asset is not None:
                current = texts.of(asset, compared)
                ok = all(not cells.get(k) or cells[k] == current.get(k, "") for k in compared)
            kind = ReturnRow.Kind.RESULT if cells.get("result") else (
                ReturnRow.Kind.BLANK if ok else ReturnRow.Kind.CHANGED_ONLY)
            cells["asset_ref"] = ref
            if asset is not None:
                if ref in seen:
                    cells["_duplicate"] = True
                seen.add(ref)
            elif kind == ReturnRow.Kind.BLANK:
                kind = ReturnRow.Kind.RESULT
            made.append(ReturnRow(
                return_ref=ret, sheet=sheet or UNKNOWN_SHEET, row_number=item["number"], asset=asset, cells=cells,
                checksum_ok=ok, kind=kind))
        elif any(v for k, v in cells.items() if k != "subsystem"):
            made.append(ReturnRow(
                return_ref=ret, sheet=sheet or UNKNOWN_SHEET, row_number=item["number"], cells=cells,
                checksum_ok=None, kind=ReturnRow.Kind.NEW))
    if made:  # one insert and one block of audit entries, not a pair of writes per row
        ReturnRow.objects.bulk_create(made, batch_size=500)
        write_created(made, user=acting.get())


def _store_rows(ret, copy_id, sheets):
    on_copy = {a.asset_ref: a for a in Asset.objects.filter(pk__in=rounds_api.copy_asset_ids(copy_id))}
    seen = set()
    for sheet in sheets:
        for row in sheet.rows:
            cells = {k: v for k, v in row.cells.items() if v.strip()}
            if row.ref:
                ok = reader.checksum_holds(sheet, row)
                asset = on_copy.get(row.ref)
                if cells.get("result"):
                    kind = ReturnRow.Kind.RESULT
                elif not ok:
                    kind = ReturnRow.Kind.CHANGED_ONLY
                else:
                    kind = ReturnRow.Kind.BLANK
                cells["asset_ref"] = row.ref
                if asset is not None:
                    if row.ref in seen:
                        cells["_duplicate"] = True
                    seen.add(row.ref)
                elif kind == ReturnRow.Kind.BLANK:
                    kind = ReturnRow.Kind.RESULT  # an unknown asset is always reported
                ReturnRow.objects.create(
                    return_ref=ret, sheet=sheet.title, row_number=row.number, asset=asset, cells=cells,
                    checksum_ok=ok, kind=kind)
            elif any(v.strip() for k, v in row.cells.items() if k != "subsystem"):
                ReturnRow.objects.create(
                    return_ref=ret, sheet=sheet.title, row_number=row.number, cells=cells,
                    checksum_ok=None, kind=ReturnRow.Kind.NEW)


def _refresh(ret):
    """Run the checks, bring the stored exceptions in step with them, return the evaluations."""
    evals = ev_mod.evaluate(ret)
    existing = {(e.row_id, e.kind, e.message): e for e in ret.exceptions.all()}
    keep, new = set(), []
    for ev in evals:
        prefix = f"{ev.row.sheet} row {ev.row.row_number}: "
        for fnd in sorted(ev.findings, key=lambda x: ev_mod.RANK[x.kind]):
            key = (ev.row.pk, fnd.kind, prefix + fnd.message)
            if key in keep:
                continue
            keep.add(key)
            if key not in existing:
                new.append(ReturnException(
                    return_ref=ret, row=ev.row, kind=fnd.kind, message=key[2], actions=ev_mod.KINDS[fnd.kind],
                    column_key=fnd.column))
            elif existing[key].column_key != fnd.column:
                existing[key].column_key = fnd.column
                existing[key].save()
    if new:  # one insert and one block of audit entries, not a pair of writes per finding
        ReturnException.objects.bulk_create(new, batch_size=500)
        write_created(new, user=acting.get())
    for key, exc in existing.items():
        if key not in keep:
            exc.delete()
    skipped = set(ReturnException.objects.filter(
        return_ref=ret, resolution=ReturnException.Resolution.SKIP_ROW).values_list("row_id", flat=True))
    for ev in evals:
        want = ev.row.pk in skipped
        if ev.row.skipped != want:
            ev.row.skipped = want
            ev.row.save()
    return evals


def _staged(return_id):
    ret = Return.objects.select_related("copy__round__site", "copy__round__contract").get(pk=return_id)
    if ret.status != Return.Status.STAGED:
        raise ValidationError(f"This return is already {ret.status}.")
    return ret


def _left(ret):
    return ret.exceptions.filter(resolution="", row__skipped=False).count()


# -- resolve, reject -------------------------------------------------------------------------------
ROUTINE_KINDS = ("read_only_changed", "new_location", "unknown_initials", "child_elsewhere", "no_result")


def _bare(exc) -> str:
    prefix = f"{exc.row.sheet} row {exc.row.row_number}: " if exc.row_id else ""
    return exc.message[len(prefix):] if prefix and exc.message.startswith(prefix) else exc.message


def _similar(exc):
    """Other unresolved exceptions of the same return, kind and message (after the row prefix), rows not skipped."""
    key = _like(exc)
    return [e for e in ReturnException.objects.filter(
        return_ref_id=exc.return_ref_id, kind=exc.kind, resolution="", row__skipped=False
    ).exclude(pk=exc.pk).select_related("row") if _like(e) == key]


def _like(exc):
    return (exc.kind, ev_mod.look_alike_key(exc.kind, _bare(exc), exc.column_key))


def _set(exc, action, picked_id, user):
    exc.resolution = action
    exc.picked_id = picked_id if action == "pick" else None
    exc.resolved_by = user
    exc.resolved_at = timezone.now()
    exc.save()


def _set_many(excs, action, picked_id, user):
    """Resolve many exceptions with one bulk_update and one block of audit entries: the same `update` entry per
    exception that `save()` writes through the audit signals."""
    before = [snapshot(e) for e in excs]
    now = timezone.now()
    for e in excs:
        e.resolution = action
        e.picked_id = picked_id if action == "pick" else None
        e.resolved_by = user
        e.resolved_at = now
        e.updated_at = now  # auto_now only fires in save()
    ReturnException.objects.bulk_update(
        excs, ["resolution", "picked_id", "resolved_by", "resolved_at", "updated_at"], batch_size=500)
    AuditEntry.objects.bulk_create([
        AuditEntry(user=user, action="update", model=e._meta.label, object_id=str(e.pk), before=b, after=snapshot(e))
        for e, b in zip(excs, before)], batch_size=500)


def resolve(exception_id: int, action: str, user, picked_id: int | None = None,
            apply_to_similar: bool = False) -> int:
    """Resolve one exception; with apply_to_similar also its look-alikes. Returns how many were resolved."""
    exc = ReturnException.objects.select_related("return_ref", "row").get(pk=exception_id)
    ret = _staged(exc.return_ref_id)
    if action not in exc.actions:
        raise ValidationError("That action is not allowed for this exception.")
    if action == "pick" and picked_id not in {c["id"] for c in pick_choices(exc.pk)}:
        raise ValidationError("That choice is not valid for this exception.")
    with acting_user(user), transaction.atomic():
        _set(exc, action, picked_id, user)
        done = 1
        if apply_to_similar:
            valid, chosen = {}, []  # pick choices depend only on kind and sheet: ask once per pair
            for other in _similar(exc):
                if action not in other.actions:
                    continue
                if action == "pick":
                    key = (other.kind, other.row.sheet if other.row_id else None)
                    if key not in valid:
                        valid[key] = {c["id"] for c in pick_choices(other.pk)}
                    if picked_id not in valid[key]:
                        continue
                chosen.append(other)
            if chosen:
                _set_many(chosen, action, picked_id, user)
            done += len(chosen)
        _refresh(ret)
    return done


def similar_counts(return_id: int) -> dict[int, int]:
    """{exception id: how many OTHER unresolved exceptions (rows not skipped) share its kind and bare message}.
    Resolved exceptions and those on skipped rows get 0. One query, grouped in memory."""
    rows = list(ReturnException.objects.filter(return_ref_id=return_id).select_related("row"))
    open_ = {e.pk for e in rows if not e.resolution and not (e.row_id and e.row.skipped)}
    groups = {}
    for e in rows:
        if e.pk in open_:
            groups[_like(e)] = groups.get(_like(e), 0) + 1
    return {e.pk: groups[_like(e)] - 1 if e.pk in open_ else 0 for e in rows}


def similar_count(exception_id: int) -> int:
    """How many other unresolved exceptions the same resolution would also cover."""
    exc = ReturnException.objects.select_related("row").get(pk=exception_id)
    if exc.resolution or (exc.row_id and exc.row.skipped):
        return 0
    return len(_similar(exc))


def accept_routine(return_id: int, user) -> dict:
    """Accept every unresolved routine exception in one pass; returns the count per kind (kinds above 0)."""
    ret = _staged(return_id)
    counts = {}
    with acting_user(user), transaction.atomic():
        for exc in ret.exceptions.filter(resolution="", row__skipped=False, kind__in=ROUTINE_KINDS).order_by("pk"):
            if "accept" in exc.actions:
                _set(exc, "accept", None, user)
                counts[exc.kind] = counts.get(exc.kind, 0) + 1
        _refresh(ret)
    return counts


def routine_open(return_id: int) -> dict:
    """Unresolved routine exceptions by kind (the screen's button count)."""
    out = {}
    for kind in ReturnException.objects.filter(
            return_ref_id=return_id, resolution="", row__skipped=False, kind__in=ROUTINE_KINDS
    ).values_list("kind", flat=True):
        out[kind] = out.get(kind, 0) + 1
    return out


def pick_choices(exception_id: int) -> list[dict]:
    """The valid choices of a `pick` exception as {id, name}."""
    exc = ReturnException.objects.select_related("return_ref", "row").get(pk=exception_id)
    ctx = ev_mod.Ctx(exc.return_ref)
    if exc.kind == "unknown_class":
        root = ctx.root_by_title.get(exc.row.sheet)
        return sorted(
            ({"id": c.pk, "name": ctx.class_path(c)} for c in ctx.classes_under(root)), key=lambda d: d["name"])
    if exc.kind == "new_location":
        return [{"id": loc.pk, "name": " / ".join(loc.path())} for loc in ctx.locations.values()]
    if exc.kind == "unknown_manufacturer":
        return [{"id": m.pk, "name": m.name} for m in Manufacturer.objects.order_by("name")]
    return []


# -- fix rows on the review page (stage 4a5-1e) ---------------------------------------------------
NO_ACCESS = RoundResult.Result.NOT_TESTED_ACCESS
NO_ACCESS_ONLY_FAIL = "Only a failed row can be changed to no access."
DEFECT_KEYS = (
    "defect_description", "defect_severity", "defect_category", "defect_material", "defect_labour", "defect_plant",
    "defect_needs_inspection")


def _cell(row, key) -> str:
    return (row.cells.get(key) or "").strip()


def _is_fail(row) -> bool:
    return ev_mod.RESULTS.get(_cell(row, "result").lower(), "") == ev_mod.FAIL


def _desc_key(row) -> str:
    return _cell(row, "defect_description").lower()


def _row_and_return(row_id):
    row = ReturnRow.objects.select_related("asset__asset_class", "asset__location").get(pk=row_id)
    return row, _staged(row.return_ref_id)


def _targets(row, ret, exception_id, similar):
    """The row itself, then the rows of the exception and of its look-alikes (`similar(exc)` gives those)."""
    if exception_id is None:
        return [row]
    exc = ReturnException.objects.select_related("row__asset__asset_class", "row__asset__location").get(
        pk=exception_id)
    if exc.return_ref_id != ret.pk or exc.row_id is None:
        raise ValidationError("That exception is not on this return.")
    rows = {row.pk: row}
    for r in [exc.row, *similar(exc)]:
        rows.setdefault(r.pk, r)
    return list(rows.values())


def _similar_rows(exc):
    return [e.row for e in _similar(exc)]


def _write_cells(ret, user, changes):
    """Store `changes` ([(row, {key: new text})]; empty removes the key), one audit entry per changed row holding only
    the changed keys, then check once. Returns the number of rows changed."""
    changed, entries = [], []
    for row, new in changes:
        before, after = {}, {}
        for key, text in new.items():
            old = row.cells.get(key) or ""
            if old.strip() == text:
                continue
            before[key], after[key] = old, text
            if text:
                row.cells[key] = text
            else:
                row.cells.pop(key, None)
        if after:
            row.updated_at = timezone.now()  # auto_now only fires in save()
            changed.append(row)
            entries.append(AuditEntry(
                user=user, action="update", model=row._meta.label, object_id=str(row.pk), before=before, after=after))
    if changed:
        ReturnRow.objects.bulk_update(changed, ["cells", "updated_at"], batch_size=500)
        AuditEntry.objects.bulk_create(entries, batch_size=500)
    _refresh(ret)
    return len(changed)


def correct_row(row_id: int, values: dict, user, apply_to_similar_of: int | None = None) -> int:
    """Set the given columns of a staged row (stage 4a5-1e 1.1 and 1.2). Trimmed; an empty value removes the key.

    With `apply_to_similar_of` (an exception id) the same values go to that exception's row and every look-alike
    row in one pass. A value the import's checks would refuse is stored nowhere: nothing is saved. Returns the
    number of rows changed."""
    row, ret = _row_and_return(row_id)
    keys = set(rounds_api.column_keys())
    for key in values:
        if key not in keys:
            raise ValidationError(f"{key} is not a column of this return.")
    new = {k: (v or "").strip() for k, v in values.items()}
    with acting_user(user), transaction.atomic():
        targets = _targets(row, ret, apply_to_similar_of, _similar_rows)
        ctx = ev_mod.Ctx(ret)
        problems = []
        for r in targets:
            for msg in ev_mod.refusals(ctx, r, new):
                problems.append(f"{r.sheet} row {r.row_number}: {msg}")
        if problems:
            raise ValidationError(problems)
        return _write_cells(ret, user, [(r, new) for r in targets])


def _no_access_similar(exc):
    """The other rows with an open exception of the same kind and the same defect description (case-blind,
    trimmed) that are Fail rows and not skipped (1.3)."""
    want = _desc_key(exc.row)
    rows = {}
    for e in ReturnException.objects.filter(
            return_ref_id=exc.return_ref_id, kind=exc.kind, resolution="", row__skipped=False
    ).exclude(row_id=exc.row_id).select_related("row__asset__asset_class", "row__asset__location"):
        if e.row_id not in rows and _is_fail(e.row) and _desc_key(e.row) == want:
            rows[e.row_id] = e.row
    return list(rows.values())


def _no_access_cells(row) -> dict:
    notes = "; ".join(t for t in (_cell(row, "tech_notes"), _cell(row, "defect_description")) if t)
    new = {"result": NO_ACCESS, "tech_notes": notes}
    new.update({k: "" for k in DEFECT_KEYS if k in row.cells})
    return new


def mark_no_access(row_id: int, user, apply_to_similar_of: int | None = None) -> int:
    """Change a failed row to `Not tested - no access`: its defect description joins the notes and the defect columns
    are cleared (stage 4a5-1e 1.3). With `apply_to_similar_of` (an exception id) every Fail row with the same kind and
    defect description goes too. Returns the number of rows changed."""
    row, ret = _row_and_return(row_id)
    if not _is_fail(row):
        raise ValidationError(NO_ACCESS_ONLY_FAIL)
    with acting_user(user), transaction.atomic():
        targets = _targets(row, ret, apply_to_similar_of, _no_access_similar)
        targets = [r for r in targets if r.pk == row.pk or _is_fail(r)]
        return _write_cells(ret, user, [(r, _no_access_cells(r)) for r in targets])


def no_access_counts(return_id: int) -> dict[int, int]:
    """{exception id: how many OTHER Fail rows `mark_no_access` would also change}, for open exceptions on Fail
    rows only. One query, grouped in memory."""
    excs = [e for e in ReturnException.objects.filter(
        return_ref_id=return_id, resolution="", row__skipped=False).select_related("row") if _is_fail(e.row)]
    groups = {}
    for e in excs:
        groups.setdefault((e.kind, _desc_key(e.row)), set()).add(e.row_id)
    return {e.pk: len(groups[(e.kind, _desc_key(e.row))]) - 1 for e in excs}


def fix_inputs(return_id: int) -> dict[int, list[dict]]:
    """{exception id: the inputs of its inline fix form} for the open `missing_required` and `bad_value` exceptions
    whose column is a copy column (stage 4a5-1e 2.1 and 2.2). An input is {key, label, select: None | [values]}:
    a select for Result, the contract's severity levels and a value-list field; a text input otherwise."""
    ret = Return.objects.select_related("copy__round__site", "copy__round__contract").get(pk=return_id)
    excs = list(ReturnException.objects.filter(
        return_ref=ret, resolution="", row__skipped=False, kind__in=("missing_required", "bad_value")
    ).exclude(column_key=""))
    if not excs:
        return {}
    ctx = ev_mod.Ctx(ret)
    keys = set(rounds_api.column_keys())
    lists = {}  # value-list id -> its current values, asked once each

    def options(key):
        fld = ctx.fields.get(key)
        if key == "result":
            return result_values()
        if key == "defect_severity":
            return [s.name for s in sorted(ctx.levels.values(), key=lambda s: s.rank)]
        if key == "defect_category" and ctx.categories:
            return list(ctx.categories.values())
        if fld is not None and fld.type == Field.Type.LIST and fld.value_list_id:
            if fld.value_list_id not in lists:
                lists[fld.value_list_id] = list(fld.value_list.items.filter(retired_at__isnull=True)
                                                .order_by("order", "id").values_list("value", flat=True))
            return lists[fld.value_list_id]
        return None

    out = {}
    for e in excs:
        if e.column_key not in keys:
            continue
        out[e.pk] = [{"key": k, "label": ctx.label(k), "select": options(k)}
                     for k in ev_mod.fix_keys(e.kind, e.column_key, e.message)]
    return out


def row_history(return_id: int, limit: int = 50) -> list[dict]:
    """The row corrections of a return, newest first, as {at, user, text} with one text per changed key:
    `Row <n>: <column label> '<old>' -> '<new>'` (`(blank)` for none). Only the entries `_write_cells` writes: their
    before/after hold cell keys alone, not a full row snapshot."""
    ret = Return.objects.select_related("copy__round__site").get(pk=return_id)
    rows = {r.pk: r.row_number for r in ReturnRow.objects.filter(return_ref=ret)}
    site = ret.copy.round.site
    labels = {c["key"]: c["label"] for c in rounds_api.copy_info(ret.copy_id)["columns"] if c["label"]}
    fields = dict(Field.objects.values_list("key", "label"))
    entries = AuditEntry.objects.filter(
        model="returns.ReturnRow", action="update", object_id__in=[str(pk) for pk in rows]
    ).select_related("user").order_by("-at", "-id")
    out = []
    for e in entries:
        if not e.after or "return_id" in e.after:
            continue  # a snapshot written by a plain save (the skipped flag), not a correction
        for key, new in e.after.items():
            label = (labels.get(key) or (getattr(site, f"level{key[-1]}_name", "") if key.startswith("level") else "")
                     or rounds_api.core_label(key) or fields.get(key) or key)
            old = (e.before or {}).get(key) or ""
            out.append({
                "at": e.at, "user": e.user.get_username() if e.user else "system",
                "text": f"Row {rows[int(e.object_id)]}: {label} '{old or '(blank)'}' -> '{new or '(blank)'}'"})
        if len(out) >= limit:
            break
    return out[:limit]


def reject(return_id: int, user) -> None:
    ret = _staged(return_id)
    with acting_user(user), transaction.atomic():
        _reject(ret, user)


def _reject(ret, user) -> None:
    ret.status = Return.Status.REJECTED
    ret.rejected_by = user
    ret.rejected_at = timezone.now()
    ret.save()
    rounds_api.set_copy_status(ret.copy_id, "issued")


# -- send back (stage 3b-3 brief 5) ----------------------------------------------------------------
MARK_FILL = "FFF0C8"
MARK_AUTHOR = "SARA"
NOT_DATA_SHEETS = ("Tasks", "Help", "Lists", "Meta")
FIRST_VISIBLE_COLUMN = 3  # column C; A holds the hidden asset ref


def sent_back_name(ret) -> str:
    """`{stem of the uploaded file}_sent-back.xlsx`; the issued file's stem when the name was not kept."""
    stem = Path(ret.original_name).stem if ret.original_name else Path(rounds_api.file_name(ret.copy)).stem
    return safe_name(f"{stem}_sent-back.xlsx")


def _annotated(ret) -> tuple[bytes, int]:
    """The uploaded workbook with the open exceptions marked (formatting and comments only)."""
    from io import BytesIO

    from openpyxl import load_workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import PatternFill

    ret.file.open("rb")
    try:
        wb = load_workbook(BytesIO(ret.file.read()))
    finally:
        ret.file.close()
    issued = load_workbook(BytesIO(rounds_api.copy_info(ret.copy_id)["file"]))
    marks = PatternFill("solid", start_color=MARK_FILL, end_color=MARK_FILL)
    for ws in wb.worksheets:
        if ws.title in NOT_DATA_SHEETS:
            continue
        base = issued[ws.title] if ws.title in issued.sheetnames else None
        for row in ws.iter_rows():
            for cell in row:
                if cell.comment is not None and cell.comment.author == MARK_AUTHOR:
                    cell.comment = None
                if base is not None and cell.row <= base.max_row and cell.column <= base.max_column:
                    cell.fill = copy_style(base.cell(row=cell.row, column=cell.column).fill)
                else:
                    cell.fill = PatternFill(fill_type=None)
    notes: dict[tuple[str, int, int], list[str]] = {}
    for exc in ret.exceptions.filter(resolution="", row__isnull=False, row__skipped=False
                                     ).select_related("row").order_by("pk"):
        ws = wb[exc.row.sheet] if exc.row.sheet in wb.sheetnames else None
        if ws is None:
            continue
        col = next((c.column for c in ws[1] if exc.column_key and c.value == exc.column_key), FIRST_VISIBLE_COLUMN)
        prefix = f"{exc.row.sheet} row {exc.row.row_number}: "
        text = exc.message[len(prefix):] if exc.message.startswith(prefix) else exc.message
        notes.setdefault((exc.row.sheet, exc.row.row_number, col), []).append(text)
    for (sheet, row, col), lines in notes.items():
        cell = wb[sheet].cell(row=row, column=col)
        cell.fill = marks
        cell.comment = Comment("\n".join(lines), MARK_AUTHOR)
    out = BytesIO()
    wb.save(out)
    return out.getvalue(), sum(len(v) for v in notes.values())


def copy_style(fill):
    from copy import copy

    return copy(fill)


def open_marked_count(return_id: int) -> int:
    """How many open exceptions a send back would mark (those on rows that are not skipped)."""
    return ReturnException.objects.filter(
        return_ref_id=return_id, resolution="", row__isnull=False, row__skipped=False).count()


def send_back(return_id: int, user) -> int:
    """Mark the technician's file with the open exceptions, store it, then reject the return."""
    ret = _staged(return_id)
    if ret.source == Return.Source.COMPLETED:
        raise ValidationError(SEND_BACK_REFUSED)
    with acting_user(user), transaction.atomic():
        data, _n = _annotated(ret)
        ret.sent_back_file.save(sent_back_name(ret), ContentFile(data), save=False)
        ret.sent_back_by = user
        ret.sent_back_at = timezone.now()
        _reject(ret, user)
    return ret.pk


# -- review --------------------------------------------------------------------------------------
def _changes_asset(ev) -> bool:
    return bool(ev.changes or ev.set_values or ev.clear_values or ev.parent_barcode is not None)


def _preview(row, site_key: str) -> dict:
    """What the row says, for the exceptions panel: its cells as stored (4a5-1e corrections included) and, when the
    row is matched, its asset. Uses only what the caller already loaded (row, row.asset, its location and class)."""
    cells, asset = row.cells or {}, row.asset

    def text(key):
        return str(cells.get(key) or "").strip()

    levels = [text(k) for k in ev_mod.LEVEL_KEYS]
    cls = text("asset_class").split(" / ")[-1].strip() or (asset.asset_class.name if asset else "")
    return {
        "asset_ref": (asset.asset_ref if asset else "") or text("asset_ref"),
        "site_ref": (text(site_key) or (str((asset.values or {}).get(site_key) or "").strip() if asset else ""))
        if site_key else "",
        "asset_class": cls,
        "location": " / ".join(p for p in levels if p) or (" / ".join(asset.location.path()) if asset else ""),
        "result": text("result"), "defect_description": text("defect_description"),
        "tech_notes": text("tech_notes"), "defect_severity": text("defect_severity"),
    }


def review(return_id: int) -> dict:
    ret = Return.objects.select_related("copy__round__site", "copy__round__contract").get(pk=return_id)
    evals = ev_mod.evaluate(ret)  # also merges the provider kinds into RANK
    ctx = ev_mod.Ctx(ret)
    if ret.source == Return.Source.COMPLETED:  # the contractor's file has no SARA sheets: order by first appearance
        order = {}
        for title in ret.rows.order_by("id").values_list("sheet", flat=True):
            order.setdefault(title, len(order))
    else:
        order = {s.title: i for i, s in enumerate(reader.read_sheets(reader.load(ev_mod._file_bytes(ret))))}
    freq = {f.pk: f for f in Frequency.objects.all()}
    rules = {r["id"]: r for r in rules_api.list_rules(ctx.contract.pk)}
    for rule_id, nums in rules_api.round_numbers(ret.copy.round_id).items():  # the round's own numbers (4a5-1)
        if rule_id in rules:
            rules[rule_id] = {**rules[rule_id], **nums}
    site_field = core_fields.field_for_role("site_ref")
    site_key = site_field.key if site_field else ""
    exceptions = [{
        "preview": _preview(e.row, site_key),
        "id": e.pk, "kind": e.kind, "sheet": e.row.sheet, "row": e.row.row_number, "message": e.message,
        "row_id": e.row_id,
        "actions": e.actions if e.kind in ev_mod.KINDS else ev_mod.actions_for(e.kind),
        "resolution": e.resolution, "picked_id": e.picked_id,
    } for e in sorted(
        ret.exceptions.select_related("row__asset__location", "row__asset__asset_class"),
        key=lambda e: (order.get(e.row.sheet, 99), e.row.row_number, ev_mod.rank(e.kind), e.pk))]
    new_assets, changes, results, defects, removals, changed = [], [], [], [], [], set()
    reported = set()
    for ev in sorted(evals, key=lambda v: (order.get(v.row.sheet, 99), v.row.row_number)):
        if ev.row.skipped:
            continue
        row, where = ev.row, {"sheet": ev.row.sheet, "row": ev.row.row_number}
        ref = ev.asset.asset_ref if ev.asset else ""
        is_new = row.kind == ReturnRow.Kind.NEW
        if is_new:
            new_assets.append({
                **where, "location": " / ".join(p for p in (ev.levels or ()) if p),
                "asset_class": ctx.class_display(ctx.class_by_id[ev.class_id]) if ev.class_id else "",
                "values": {k: str(v) for k, v in ev.set_values.items()}, "parent_barcode": ev.parent_barcode or "",
                "barcode": ev.barcode, "rate_variant": ev.rate_variant or ""})
        elif _changes_asset(ev):
            changed.add(ev.asset.pk)
        for ch in ev.changes:
            changes.append({**where, "asset_ref": ref, **ch})
        if ev.result and (is_new or ev.asset is not None) and not row.cells.get("_duplicate"):
            if not is_new:
                reported.add(ev.asset.pk)
            results.append({
                **where, "asset_ref": ref, "result": ev.result, "tech_initials": ev.initials,
                "date_serviced": ev.date_serviced.isoformat() if ev.date_serviced else "", "tech_notes": ev.notes,
                "frequencies": [freq[f].code for f in ev.frequency_ids],
                "work_orders": [{"frequency": freq[f].code, "client_wo": rules[r]["client_wo"],
                                 "contractor_wo": rules[r]["contractor_wo"]} for f, r in ev.work_orders]})
        if ev.defect:
            defects.append({
                **where, "asset_ref": ref, "description": ev.defect["description"],
                "severity": SeverityLevel.objects.get(pk=ev.defect["severity_id"]).name,
                "category": ev.defect["category"],
                "material": ev.defect["material"], "labour": ev.defect["labour"], "plant": ev.defect["plant"],
                "needs_inspection": ev.defect["needs_inspection"]})
        if ev.result == ev_mod.REMOVED and ev.asset is not None:
            removals.append({**where, "asset_ref": ref})
    not_reported = [
        {"asset_ref": a.asset_ref, "location": str(a.location), "asset_class": ctx.class_display(a.asset_class)}
        for a in Asset.objects.filter(pk__in=ctx.copy_assets - reported).select_related(
            "location", "asset_class").order_by("asset_ref")]
    captured, still_missing = _capture_review(evals)
    failed_again, passed_open = _defect_review(evals)
    summary = {
        "captured": captured, "still_missing": len(still_missing),
        "new_assets": len(new_assets), "changed_assets": len(changed), "results": len(results),
        "work_orders": sum(len(r["work_orders"]) for r in results), "defects": len(defects),
        "removed": len(removals), "not_reported": len(not_reported), "exceptions_left": _left(ret)}
    return {"summary": summary, "exceptions": exceptions, "new_assets": new_assets, "changes": changes,
            "results": results, "defects": defects, "removals": removals, "not_reported": not_reported,
            "still_missing": still_missing, "failed_again": failed_again, "passed_open": passed_open}


def _close_rectified_on_pass(evals, rnd, user) -> int:
    """Rule only (4a9 B3): every rectified defect on an asset with a Pass in this return is closed, on the date
    serviced, by the round. A Fail leaves it rectified; open, quoted and approved defects are never closed by a pass."""
    passed = {}
    for e in evals:
        if e.result == ev_mod.PASS and e.asset is not None and not e.row.cells.get("_duplicate"):
            passed.setdefault(e.asset.pk, e.date_serviced or timezone.localdate())
    closed = 0
    for d in Defect.objects.filter(asset_id__in=list(passed), status=Defect.Status.RECTIFIED).order_by("pk"):
        core_defects.close_by_pass(d, user, serviced_on=passed[d.asset_id], round_=rnd)
        closed += 1
    return closed


def _defect_review(evals):
    """(failed again, passed with open defects) for the review: each a list of dicts {id, number, asset_ref,
    description, status}. Worked out from the return's rows and the defects as they stand."""
    by_asset = {e.asset.pk: e for e in evals if e.asset is not None and e.result and not e.row.skipped}
    again, passed_open = [], []
    for d in Defect.objects.filter(asset_id__in=list(by_asset)).exclude(status=Defect.Status.CLOSED).select_related(
            "asset").order_by("pk"):
        e = by_asset[d.asset_id]
        item = {"id": d.pk, "number": d.number, "asset_ref": d.asset.asset_ref, "description": d.description,
                "status": d.get_status_display()}
        if e.result == ev_mod.FAIL and e.defect and d.status == Defect.Status.RECTIFIED:
            again.append(item)
        elif e.result == ev_mod.PASS and d.status != Defect.Status.RECTIFIED:
            passed_open.append(item)
    return again, passed_open


def _capture_review(evals):
    """(captured this round, still missing): existing assets that needed capture before this return and, with the
    values it brings, no longer do; and the ones that still lack something (4a9 A3). Worked out, never stored."""
    rules = capture.Rules()
    captured, still = 0, []
    ids = [ev.asset.pk for ev in evals if ev.asset is not None]
    loaded = {a.pk: a for a in Asset.objects.filter(pk__in=ids).select_related(
        "site", "location", "asset_class__group")}  # one query: the rules read each asset's site and location
    for ev in evals:
        if ev.row.skipped or ev.asset is None or ev.row.kind == ReturnRow.Kind.NEW:
            continue
        asset = loaded[ev.asset.pk]
        before = rules.missing(asset)
        if not before:
            continue
        after_values = {k: v for k, v in (asset.values or {}).items() if k not in (ev.clear_values or ())}
        after_values.update(ev.set_values or {})
        after = rules.missing(SimpleNamespace(
            values=after_values, asset_class=asset.asset_class, asset_class_id=asset.asset_class_id,
            location=asset.location, site=asset.site))
        if after:
            still.append({"asset_ref": asset.asset_ref, "location": str(asset.location), "missing": ", ".join(after)})
        else:
            captured += 1
    return captured, still


# -- approval ------------------------------------------------------------------------------------
def approve(return_id: int, user) -> dict:
    with acting_user(user), transaction.atomic():
        ret = Return.objects.select_for_update().get(pk=return_id)
        ret = _staged(ret.pk)
        evals = _refresh(ret)
        left = _left(ret)
        if left:
            raise ValidationError(f"Resolve every exception before approving ({left} left).")
        return _apply(ret, [e for e in evals if not e.row.skipped], user)


def _plain(values):
    return {k: (v if isinstance(v, (bool, int, float, str)) or v is None else str(v)) for k, v in values.items()}


def _apply(ret, evals, user):
    copy, rnd = ret.copy, ret.copy.round
    ctx = ev_mod.Ctx(ret)
    site = rnd.site
    counts = {"new_assets": 0, "changed_assets": 0, "results": 0, "work_orders": 0, "defects": 0,
              "removed": 0, "not_reported": 0}

    picked = {}
    for e in evals:
        if e.alias:
            text, mid = e.alias
            if picked.setdefault(text.lower(), (text, mid))[1] != mid:
                raise ValidationError(f"Manufacturer '{text}' is picked as two different manufacturers.")

    # 1. new locations, once each
    made = {}
    for e in evals:
        if e.create_location and e.levels:
            made[tuple(e.levels)] = made.get(tuple(e.levels)) or Location.objects.get_or_create(
                site=site, level1=e.levels[0], level2=e.levels[1], level3=e.levels[2], level4=e.levels[3])[0].pk

    def where(e):
        return e.location_id or made[tuple(e.levels)]

    # 2. new assets; parents once all exist
    created, by_barcode = {}, {}
    for e in evals:
        if e.row.kind != ReturnRow.Kind.NEW:
            continue
        asset = Asset.objects.create(
            site=site, location_id=where(e), asset_class_id=e.class_id, values=dict(e.set_values),
            rate_variant=e.rate_variant or "")
        rounds_api.add_copy_asset(copy.pk, asset.pk)
        e.asset = created[e.row.pk] = asset
        if e.barcode:
            by_barcode[e.barcode.lower()] = asset
        counts["new_assets"] += 1

    def set_parent(asset, barcode):
        parent = by_barcode.get(barcode.lower()) if barcode else None
        if barcode and parent is None:
            parent = ev_mod._parent(ctx, barcode)
        if parent is not None:
            node = parent
            while node is not None and node.pk != asset.pk:
                node = node.parent
            if node is not None or parent.site_id != asset.site_id or not parent.asset_class.container:
                parent = None
        asset.parent = parent
        return True

    for e in evals:
        if e.row.kind == ReturnRow.Kind.NEW and e.parent_barcode:
            if set_parent(e.asset, e.parent_barcode):
                e.asset.save()

    # 3. changes to existing assets
    for e in evals:
        if e.row.kind == ReturnRow.Kind.NEW or e.asset is None or not _changes_asset(e) and not e.class_changed:
            continue
        asset = Asset.objects.get(pk=e.asset.pk)
        values = dict(asset.values or {})
        values.update(e.set_values)
        for key in e.clear_values:
            values.pop(key, None)
        asset.values = values
        if e.levels is not None and where(e) != asset.location_id:
            asset.location_id = where(e)
        if e.class_changed and e.class_id:
            asset.asset_class_id = e.class_id
        if e.rate_variant is not None:
            asset.rate_variant = e.rate_variant
        if e.parent_barcode is not None:
            set_parent(asset, e.parent_barcode)
        asset.save()
        ctx.__dict__.pop("containers", None)  # a changed asset (barcode, place, class) invalidates the parent lookup
        e.asset = asset
        counts["changed_assets"] += 1
    for text, mid in picked.values():
        if not (Manufacturer.objects.filter(name__iexact=text).exists()
                or ManufacturerAlias.objects.filter(alias__iexact=text).exists()):
            ManufacturerAlias.objects.create(manufacturer_id=mid, alias=text)

    # 4 to 7. results, work orders, defects, removals. Results, links and their audit entries go in as blocks
    # (4a12 D): one insert each, not a handful of queries per row.
    freq = {f.pk: f for f in Frequency.objects.all()}
    known_techs = set(Technician.objects.values_list("pk", flat=True))
    reported, staged_results, staged_links, tech_links, freq_links = set(), [], [], [], []
    tech_through, freq_through = RoundResult.technicians.through, RoundResult.frequencies.through
    for e in evals:
        if not e.result or e.asset is None or e.row.cells.get("_duplicate"):
            continue
        res = RoundResult(
            round=rnd, asset=e.asset, source_return=ret, result=e.result, values=_plain(e.evidence),
            tech_initials=e.initials, date_serviced=e.date_serviced, tech_notes=e.notes)
        staged_results.append(res)
        tech_links.extend((res, t) for t in dict.fromkeys(e.technician_ids) if t in known_techs)
        if e.row.kind == ReturnRow.Kind.RESULT:
            reported.add(e.asset.pk)
        if e.result in (ev_mod.PASS, ev_mod.FAIL):
            freq_links.extend((res, freq[f].pk) for f in dict.fromkeys(e.frequency_ids))
            for fid, rid in e.work_orders:
                staged_links.append(ResultWorkOrder(result=res, frequency=freq[fid], rule_id=rid))
                counts["work_orders"] += 1
        counts["results"] += 1
        if e.defect:
            Defect.objects.create(
                asset=e.asset, location_id=e.asset.location_id, round=rnd, description=e.defect["description"],
                severity_id=e.defect["severity_id"], category=e.defect["category"], material_required=e.defect["material"],
                labour_required=e.defect["labour"], plant_required=e.defect["plant"],
                needs_inspection=e.defect["needs_inspection"])
            counts["defects"] += 1
        if e.result == ev_mod.REMOVED:
            for child in Asset.objects.filter(parent=e.asset, status=Asset.Status.ACTIVE):
                child.parent = None
                child.save()
            e.asset.status = Asset.Status.REMOVED
            e.asset.save()
            counts["removed"] += 1
    RoundResult.objects.bulk_create(staged_results, batch_size=500)
    write_created(staged_results, user=user)
    for link in staged_links:
        link.result_id = link.result.pk  # the results had no key when the links were made
    ResultWorkOrder.objects.bulk_create(staged_links, batch_size=500)
    write_created(staged_links, user=user)
    tech_through.objects.bulk_create(
        [tech_through(roundresult_id=r.pk, technician_id=t) for r, t in tech_links], batch_size=500)
    freq_through.objects.bulk_create(
        [freq_through(roundresult_id=r.pk, frequency_id=f) for r, f in freq_links], batch_size=500)
    counts["not_reported"] = len(ctx.copy_assets - reported)
    counts["defects_closed"] = _close_rectified_on_pass(evals, rnd, user)

    # 8. close the return
    ret.status = Return.Status.APPROVED
    ret.approved_by = user
    ret.approved_at = timezone.now()
    ret.save()
    before = rnd.status
    rounds_api.set_copy_status(copy.pk, "imported")
    rnd.refresh_from_db()
    uid = getattr(user, "pk", None)
    events.return_approved.send(sender=None, return_id=ret.pk, round_id=rnd.pk, user_id=uid)
    if before != Round.Status.APPROVED and rnd.status == Round.Status.APPROVED:
        events.round_approved.send(sender=None, round_id=rnd.pk, user_id=uid)
    return counts


def result_work_orders(round_id: int) -> list[dict]:
    rows = ResultWorkOrder.objects.filter(result__round_id=round_id).select_related(
        "result__asset", "frequency", "rule")
    out = sorted(rows, key=lambda r: (r.result.asset.asset_ref, r.frequency.months))
    own = rules_api.round_numbers(round_id)  # a rule with no row on the round keeps its own numbers
    return [{"asset_ref": r.result.asset.asset_ref, "frequency": r.frequency.code, "rule_id": r.rule_id,
             "client_wo": own.get(r.rule_id, {"client_wo": r.rule.client_wo})["client_wo"],
             "contractor_wo": own.get(r.rule_id, {"contractor_wo": r.rule.contractor_wo})["contractor_wo"]}
            for r in out]


# -- read functions for Billing and the reports (stage 4 brief 2.4) -------------------------------
def asset_history(asset_id: int) -> list[dict]:
    """The asset's round results for its record, newest first (up to 100):
    {round, date, result, technician, notes, order}. `date` is the date serviced (None when unknown)."""
    rows = RoundResult.objects.filter(asset_id=asset_id).select_related("round").order_by(
        F("date_serviced").desc(nulls_last=True), "-round_id")[:100]
    return [{"round": str(r.round), "date": r.date_serviced, "result": r.result, "technician": r.tech_initials,
             "notes": r.tech_notes, "order": r.round_id} for r in rows]


def _result_dicts(results) -> list[dict]:
    results = results.select_related("asset__asset_class__group", "asset__location").prefetch_related(
        "work_orders__frequency")
    out = []
    for r in results.order_by("asset__asset_ref", "id"):
        a = r.asset
        out.append({
            "result_id": r.pk, "asset_id": a.pk, "asset_ref": a.asset_ref,
            "class_id": a.asset_class_id, "class_name": a.asset_class.name, "group_id": a.asset_class.group_id,
            "rate_variant": a.rate_variant, "result": r.result, "date_serviced": r.date_serviced,
            "location_path": " / ".join(a.location.path()), "tech_initials": r.tech_initials,
            "work_orders": [
                {"frequency_id": w.frequency_id, "frequency_code": w.frequency.code, "rule_id": w.rule_id}
                for w in sorted(r.work_orders.all(), key=lambda w: (w.frequency.months, w.pk))],
        })
    return out


def round_result_details(round_id: int) -> list[dict]:
    """One dict per RoundResult of the round, by asset ref, for the customer templates (stage 4a3 brief 10.8):
    {asset_id, asset_ref, result, date_serviced, technician_names, tech_initials, tech_notes, frequency_codes, values}."""
    rows = RoundResult.objects.filter(round_id=round_id).select_related("asset").prefetch_related(
        "technicians", "frequencies")
    out = []
    for r in sorted(rows, key=lambda r: (r.asset.asset_ref, r.pk)):
        out.append({
            "asset_id": r.asset_id, "asset_ref": r.asset.asset_ref, "result": r.result,
            "date_serviced": r.date_serviced, "tech_initials": r.tech_initials, "tech_notes": r.tech_notes,
            "technician_names": [t.name for t in sorted(r.technicians.all(), key=lambda t: t.initials)],
            "frequency_codes": [f.code for f in sorted(r.frequencies.all(), key=lambda f: f.months)],
            "values": dict(r.values or {}),
        })
    return out


def approved_results(return_id: int) -> list[dict]:
    """One dict per RoundResult written by the return. Asset values are as they are now (at approval, when billing reads)."""
    return _result_dicts(RoundResult.objects.filter(source_return_id=return_id))


def round_results(round_id: int) -> list[dict]:
    """The same for every result of the round."""
    return _result_dicts(RoundResult.objects.filter(round_id=round_id))


_OLD_NO_WO = r": no single work order rule covers [^ ]+\.$"


def _stale_exists(ret) -> bool:
    """One query: does the return hold an exception no check raises any more (a retired kind), or a no-work-order
    one in the old wording (a round of several frequencies no longer raises that for a frequency with no rule)?"""
    ev_mod.providers()
    q = ~Q(kind__in=list(ev_mod.KINDS))
    if ret.copy.round.frequencies.count() > 1:
        q |= Q(kind="no_work_order", message__regex=_OLD_NO_WO)
    return ret.exceptions.filter(q).exists()


def refresh_if_stale(return_id: int, user) -> bool:
    """On a staged return, run the normal check when stale exceptions are stored. True when it ran."""
    ret = Return.objects.select_related("copy__round").get(pk=return_id)
    if ret.status != Return.Status.STAGED or not _stale_exists(ret):
        return False
    with transaction.atomic(), acting_user(user):
        _refresh(ret)
    return True


def recheck(return_id: int, user) -> int:
    """Run the checks again (a rate added since, say) and return the number of open exceptions (brief 3.4)."""
    ret = _staged(return_id)
    with transaction.atomic(), acting_user(user):
        _refresh(ret)
    return _left(ret)


def last_serviced(asset_ids) -> dict[int, date]:
    """The latest date serviced among each asset's results (assets with none are left out)."""
    out: dict[int, date] = {}
    for asset_id, on in RoundResult.objects.filter(asset_id__in=list(asset_ids), date_serviced__isnull=False).values_list(
            "asset_id", "date_serviced"):
        if asset_id not in out or on > out[asset_id]:
            out[asset_id] = on
    return out


def accepted_exceptions(round_id: int, kinds) -> list[dict]:
    """Exceptions of the kinds that were accepted on an approved return of the round, for the Billing Report:
    [{kind, asset_ref, reason}] where reason is the message without its "{sheet} row {n}: " prefix."""
    rows = ReturnException.objects.filter(
        return_ref__copy__round_id=round_id, return_ref__status="approved", resolution="accept", kind__in=list(kinds),
    ).select_related("row__asset").order_by("return_ref_id", "id")
    out = []
    for exc in rows:
        asset = exc.row.asset if exc.row_id else None
        out.append({"kind": exc.kind, "asset_ref": asset.asset_ref if asset else "",
                    "reason": exc.message.split(": ", 1)[-1]})
    return out


def last_result(asset_id: int) -> dict | None:
    """The asset's latest serviced result {date, result, round_period}, or None when it has never been serviced."""
    row = (RoundResult.objects.filter(asset_id=asset_id, date_serviced__isnull=False)
           .select_related("round").order_by("-date_serviced", "-pk").first())
    if row is None:
        return None
    return {"date": row.date_serviced, "result": row.result, "round_period": row.round.period_label}
