"""Carrying out a staged import, undoing it, and the skipped-rows file (stage 4a4 brief 4, 9.5, 9.8, 9.9)."""
import datetime
import io

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from openpyxl import Workbook

from sara.core.assets import create_asset
from sara.core.models import (
    Asset, AssetClass, AssetClassAlias, ClientClassCode, Field, Location, Manufacturer, ManufacturerAlias, ValueListItem,
)

from . import reader, resolve
from .models import ImportAlias, ImportRun

REFUSED_UNDO = "Assets from this import are already in a round; it cannot be undone."
NOTHING_TO_IMPORT = "Nothing to import."
STALE_AFTER = datetime.timedelta(days=7)
NOT_STALE = "Only a staged run older than 7 days can be deleted."


def is_stale(run) -> bool:
    """A staged run older than 7 days (brief 5): shown as stale and may be deleted."""
    return run.status == ImportRun.Status.STAGED and run.created_at < timezone.now() - STALE_AFTER


def delete_stale_run(run):
    """Delete a stale staged run and its file; ValidationError for any other run."""
    if not is_stale(run):
        raise ValidationError(NOT_STALE)
    name = run.file.name
    storage = run.file.storage
    run.delete()
    if name:
        storage.delete(name)


def plan_for(run):
    """Read the run's file again and analyse it with the run's mapping, answers and skip flag."""
    with run.file.open("rb") as handle:
        data = handle.read()
    sheet = reader.read(data, run.sheet_name, run.heading_row)
    plan = resolve.analyse(sheet, run.mapping, run.site, run.answers, run.skip_errors)
    return sheet, plan


def _why(planned):
    return "; ".join(f"{e.heading}: {e.message}" for e in planned.errors)


def _save_aliases(run, answers):
    """Answers given as aliases are kept: list values on the mapping, classes and manufacturers in core."""
    for key, answer in (answers.get("list_values") or {}).items():
        if answer.get("action") != "use" or not answer.get("value"):
            continue
        field_key, _, text = key.partition("|")
        text = answer.get("text") or text
        existing = ImportAlias.objects.filter(
            mapping=run.mapping, kind=ImportAlias.Kind.LIST_VALUE, field_key=field_key, source_text__iexact=text
        ).first()
        if existing:
            existing.target = answer["value"]
            existing.save()
        else:
            ImportAlias.objects.create(
                mapping=run.mapping, kind=ImportAlias.Kind.LIST_VALUE, field_key=field_key, source_text=text,
                target=answer["value"])
    for key, answer in (answers.get("classes") or {}).items():
        if answer.get("action") != "use" or not answer.get("class_id"):
            continue
        text = answer.get("text") or key.partition("|")[2]
        try:
            AssetClassAlias(asset_class_id=answer["class_id"], alias=text).save()
        except ValidationError:
            pass  # the spelling is already a name or alias; nothing to remember
    for key, answer in (answers.get("manufacturers") or {}).items():
        if answer.get("action") != "use" or not answer.get("manufacturer_id"):
            continue
        text = answer.get("text") or key
        if not ManufacturerAlias.objects.filter(alias__iexact=text).exists():
            try:
                alias = ManufacturerAlias(manufacturer_id=answer["manufacturer_id"], alias=text)
                alias.full_clean()
                alias.save()
            except ValidationError:
                pass


@transaction.atomic
def run_import(run, user=None):
    """Import one staged run in one transaction. Raises ValidationError (nothing written) when the preview
    would not allow it. The run becomes `imported` with its counts and the skipped rows."""
    run = ImportRun.objects.select_for_update().get(pk=run.pk)
    if run.status != ImportRun.Status.STAGED:
        raise ValidationError("This run has already been imported.")
    if run.mapping_id is None:
        raise ValidationError("Choose the column mapping first.")
    sheet, plan = plan_for(run)
    if plan.nothing_to_import:
        raise ValidationError(NOTHING_TO_IMPORT)
    if not plan.can_import:
        raise ValidationError("Resolve every open question and every row error (or skip them) first.")
    site = run.site
    answers = run.answers or {}

    # classes, list items, manufacturers (section 3 answers)
    made_class = {}
    for entry in plan.new_classes:
        cls = AssetClass(group_id=entry["group_id"], name=entry["name"])
        cls.full_clean()
        cls.save()
        made_class[(entry["group_id"], entry["name"].lower())] = cls
    for entry in plan.new_items:
        fld = Field.objects.get(key=entry["field_key"], active=True)
        last = ValueListItem.objects.filter(value_list_id=fld.value_list_id).aggregate(m=Max("order"))["m"] or 0
        ValueListItem.objects.create(value_list_id=fld.value_list_id, value=entry["value"], order=last + 1)
    for entry in plan.new_manufacturers:
        Manufacturer.objects.get_or_create(name=entry["name"])
    # codes (the client's own, new ones only)
    for entry in plan.new_codes:
        if entry["kind"] == "group":
            ClientClassCode.objects.create(client_id=site.client_id, class_group_id=entry["owner"], code=entry["code"])
        else:
            owner = entry["owner"]
            cls_id = owner if isinstance(owner, int) else made_class[owner].pk
            ClientClassCode.objects.create(client_id=site.client_id, asset_class_id=cls_id, code=entry["code"])
    _save_aliases(run, answers)

    # locations, left to right
    locations, created = {}, []
    existing = {(loc.level1, loc.level2, loc.level3, loc.level4): loc for loc in Location.objects.filter(site=site)}
    for planned in plan.kept:
        levels = planned.levels
        if levels in locations:
            continue
        loc = existing.get(levels)
        if loc is None:
            loc = Location.objects.create(
                site=site, level1=levels[0], level2=levels[1], level3=levels[2], level4=levels[3])
            created.append(loc.pk)
        locations[levels] = loc

    # assets
    asset_ids = []
    for planned in plan.kept:
        class_id = planned.class_id if planned.class_id else made_class[planned.new_class].pk
        try:
            asset = create_asset(
                site.pk, locations[planned.levels].pk, class_id, planned.values, user=user,
                rate_variant=planned.rate_variant)
        except ValidationError as exc:
            raise ValidationError([f"Row {planned.number}: {m}" for m in exc.messages]) from exc
        asset_ids.append(asset.pk)
    ref_of = {planned.number: asset_id for planned, asset_id in zip(plan.kept, asset_ids)}
    refs = dict(Asset.objects.filter(pk__in=asset_ids).values_list("pk", "asset_ref"))
    barcode_changes = [
        {"row": n, "asset_ref": refs[ref_of[n]], "old": old, "new": new} for n, old, new in plan.barcode_changes]

    cells_of = {x.number: x.cells for x in sheet.rows}
    skipped = [
        {"number": r.number, "values": [cells_of[r.number].get(h) or "" for h in sheet.headings], "why": _why(r)}
        for r in plan.error_rows
    ]
    run.status = ImportRun.Status.IMPORTED
    run.imported_at = timezone.now()
    run.asset_ids = asset_ids
    run.created_location_ids = created
    run.skipped_rows = skipped
    run.barcode_changes = barcode_changes
    run.counts = {
        "rows_read": plan.rows_read, "blank_skipped": plan.blank_skipped, "assets": len(asset_ids),
        "skipped": len(skipped), "locations": len(created), "classes": len(made_class),
        "list_items": len(plan.new_items), "manufacturers": len(plan.new_manufacturers),
        "codes": len(plan.new_codes), "headings": list(sheet.headings),
    }
    run.save()
    return run


def _protected_use(model, ids):
    """True when anything still points at one of `ids` of `model` through a protecting link or a many-to-many
    link (rounds, results, defects, rule scopes ...). Self-links that only clear are ignored."""
    from django.db.models import PROTECT

    for rel in model._meta.related_objects:
        if rel.related_model is model:
            continue
        if rel.many_to_many or rel.on_delete is PROTECT:
            if rel.related_model.objects.filter(**{f"{rel.field.name}__in": ids}).exists():
                return True
    return False


def can_undo(run) -> bool:
    from sara.core.models import Asset

    return run.status == ImportRun.Status.IMPORTED and not _protected_use(Asset, run.asset_ids)


@transaction.atomic
def undo_import(run):
    """Delete the run's assets and the locations it created that nothing else uses. Classes, list items,
    manufacturers, codes and aliases stay."""
    from sara.core.models import Asset

    run = ImportRun.objects.select_for_update().get(pk=run.pk)
    if run.status != ImportRun.Status.IMPORTED:
        raise ValidationError("Only an imported run can be undone.")
    if _protected_use(Asset, run.asset_ids):
        raise ValidationError(REFUSED_UNDO)
    for asset in Asset.objects.filter(pk__in=run.asset_ids):
        asset.delete()
    for loc in Location.objects.filter(pk__in=run.created_location_ids):
        if not _protected_use(Location, [loc.pk]):
            loc.delete()
    run.status = ImportRun.Status.UNDONE
    run.save()
    return run


def barcode_changes_xlsx(run) -> bytes:
    """Brief 12.6: an .xlsx of every barcode the import changed (Row, Asset ref, Old barcode, New barcode)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Barcode changes"
    ws.append(["Row", "Asset ref", "Old barcode", "New barcode"])
    for c in run.barcode_changes or []:
        ws.append([c["row"], c["asset_ref"], c["old"], c["new"]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def skipped_rows_xlsx(run) -> bytes:
    """An .xlsx of the skipped rows as they were in the file (values only) plus a last column `Why skipped`."""
    headings = (run.counts or {}).get("headings") or []
    wb = Workbook()
    ws = wb.active
    ws.title = "Skipped rows"
    ws.append([*headings, "Why skipped"])
    for row in run.skipped_rows or []:
        ws.append([*row["values"], row["why"]])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
