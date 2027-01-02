"""Held rows: listing, assigning and discarding (stage 4a11 A3).

Assigning re-reads the ticked rows from their stored cells through the run's own mapping, with the answers the
user just gave, then writes them with `importer._write`: the same code path as the import (ref numbers,
locations, codes, audit, one transaction)."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from sara.core.models import AssetClass, ClassGroup, Field

from . import importer, resolve
from .models import HeldRow
from .reader import Row, SheetData


def outstanding(site, run_id=None, kind="", subsystem="", class_text="", q=""):
    """The held rows of `site` (every run), filtered; state `held` only."""
    rows = HeldRow.objects.filter(run__site=site, state=HeldRow.State.HELD).select_related("run")
    if run_id:
        rows = rows.filter(run_id=run_id)
    if subsystem:
        rows = rows.filter(subsystem_text__icontains=subsystem)
    if class_text:
        rows = rows.filter(class_text__icontains=class_text)
    if q:
        rows = rows.filter(
            Q(description__icontains=q) | Q(make__icontains=q) | Q(model_text__icontains=q) | Q(barcode__icontains=q)
            | Q(serial__icontains=q) | Q(location__icontains=q) | Q(site_ref__icontains=q))
    rows = rows.order_by("run_id", "number")
    if kind:  # what is open is a small JSON list, so this filter runs in memory
        return [r for r in rows if any(a["kind"] == kind for a in r.open_answers)]
    return list(rows)


def _answers_for(rows, choice, user):
    """The answers that settle every open answer of `rows`, built from one `choice`:
    sub_id, class_id (use an existing class), new_name + new_group (create one), item (field_key|value)
    and add_item. Returns (answers, problems)."""
    answers, problems = {"subsystems": {}, "classes": {}, "list_values": {}}, []
    sub = ClassGroup.objects.filter(pk=choice["sub_id"], parent__isnull=True).first() if choice.get("sub_id") else None
    cls = AssetClass.objects.select_related("group").filter(pk=choice["class_id"]).first() if choice.get(
        "class_id") else None
    new_name, new_group = (choice.get("new_name") or "").strip(), choice.get("new_group")
    group = ClassGroup.objects.filter(pk=new_group).first() if new_name and new_group else None
    if new_name and not user.has_perm("core.add_assetclass"):
        problems.append("You do not have the right to create classes; use an existing class.")
        new_name = ""
    root = cls.group.root if cls else (group.root if group else sub)
    item_field, _, item_value = (choice.get("item") or "").partition("|")
    for row in rows:
        for open_ in row.open_answers:
            kind, key = open_["kind"], open_["key"]
            if kind == "subsystem" and root is not None:
                answers["subsystems"][key] = {"action": "use", "group_id": root.pk, "text": row.subsystem_text}
            elif kind == "class":
                if cls is not None:
                    answers["classes"][key] = {"action": "use", "class_id": cls.pk, "text": row.class_text}
                elif new_name and group is not None:
                    answers["classes"][key] = {"action": "create", "name": new_name, "group_id": group.pk,
                                               "text": row.class_text}
            elif kind == "list_value":
                field_key, _, text = key.partition("|")
                if choice.get("add_item"):
                    if not user.has_perm("core.add_valuelistitem"):
                        problems.append("You do not have the right to add list items; use an existing item.")
                    else:
                        answers["list_values"][key] = {"action": "add", "text": text}
                elif item_value and field_key == item_field:
                    answers["list_values"][key] = {"action": "use", "value": item_value, "text": text}
    return answers, problems


def assign(held_rows, choice, user, remember=False):
    """Assign the given HeldRows (all of one site). Returns (assigned, still_open) counts. Rows that still have an
    open answer or a row error stay held (with what is open updated). Raises ValidationError when nothing can be done."""
    held_rows = [r for r in held_rows if r.state == HeldRow.State.HELD]
    if not held_rows:
        raise ValidationError("Tick at least one held row.")
    answers, problems = _answers_for(held_rows, choice, user)
    if problems:
        raise ValidationError(problems)
    if not any(answers.values()):
        raise ValidationError("Choose a subsystem and class, create a class, or choose a list value first.")
    site = held_rows[0].run.site
    assigned = still_open = 0
    with transaction.atomic():
        by_run = {}
        for r in held_rows:
            by_run.setdefault(r.run_id, []).append(r)
        for rows in by_run.values():
            run = rows[0].run
            headings = list(dict.fromkeys(h for r in rows for h in r.cells))
            sheet = SheetData(headings=headings, rows=[Row(number=r.number, cells=dict(r.cells)) for r in rows])
            plan = resolve.analyse(sheet, run.mapping, site, answers, skip_errors=True)
            if plan.answer_errors:
                raise ValidationError(plan.answer_errors)
            ready = plan.importable
            by_number = {r.number: r for r in rows}
            keep = {(b, k) for b, bucket in answers.items() for k in bucket} if remember else set()
            if ready:
                written = importer._write(site, plan, ready, answers, run.mapping, user, remember=keep)
                now = timezone.now()
                for p, asset in zip(ready, written["assets"]):
                    row = by_number[p.number]
                    row.state, row.asset_id_made, row.assigned_at = HeldRow.State.ASSIGNED, asset.pk, now
                    row.save(update_fields=["state", "asset_id_made", "assigned_at", "updated_at"])
                    assigned += 1
            for p in plan.rows:
                if p.held or p.errors:
                    row = by_number[p.number]
                    row.open_answers = p.held
                    row.save(update_fields=["open_answers", "updated_at"])
                    still_open += 1
    if not assigned:
        raise ValidationError("None of the ticked rows could be assigned with that answer.")
    return assigned, still_open


def discard(held_rows, reason):
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Give a reason for discarding the rows.")
    rows = [r for r in held_rows if r.state == HeldRow.State.HELD]
    if not rows:
        raise ValidationError("Tick at least one held row.")
    HeldRow.objects.filter(pk__in=[r.pk for r in rows]).update(
        state=HeldRow.State.DISCARDED, discard_reason=reason[:300], updated_at=timezone.now())
    return len(rows)


def list_fields_open(rows):
    """(label, field key, items) of the list fields with an open value among `rows`, for the item dropdown."""
    keys = {a["key"].partition("|")[0] for r in rows for a in r.open_answers if a["kind"] == "list_value"}
    return [(f.label, f.key, list(f.value_list.current_items()))
            for f in Field.objects.filter(key__in=keys).select_related("value_list")]
