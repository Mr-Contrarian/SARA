"""Carrying out a staged import, undoing it, and the skipped-rows file (stage 4a4 brief 4, 9.5, 9.8, 9.9)."""
import datetime
import io

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from openpyxl import Workbook

from sara.core.assets import create_assets, create_locations
from sara.core.models import (
    Asset, AssetClass, AssetClassAlias, ClassGroup, ClientClassCode, Field, Location, Manufacturer, ManufacturerAlias, Site,
    ValueListItem,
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


def advance_site_counter(site):
    """Brief 1.4: after an import the site's next ref number is 1 + the highest number among the site's refs that
    are the prefix followed by digits, when that is higher. Undo never lowers it."""
    fld = Field.objects.filter(active=True, role=Field.Role.SITE_REF).first()
    if fld is None or not site.ref_prefix:
        return
    prefix = site.ref_prefix.lower()
    highest = 0
    for text in Asset.objects.filter(site=site).values_list(f"values__{fld.key}", flat=True):
        text = str(text or "").strip()
        tail = text[len(prefix):]
        if text.lower().startswith(prefix) and tail.isascii() and tail.isdigit():
            highest = max(highest, int(tail))
    fresh = Site.objects.select_for_update().get(pk=site.pk)
    if highest + 1 > fresh.next_ref_number:
        Site.objects.filter(pk=site.pk).update(next_ref_number=highest + 1)
        site.next_ref_number = highest + 1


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
    made_class, made_group = {}, {}
    for entry in plan.new_subsystems:  # a subsystem the answers create goes first; its stand-in id maps to the real one
        name = entry["name"].strip()
        group = ClassGroup.objects.filter(parent__isnull=True, name__iexact=name).first() or ClassGroup.objects.create(
            name=name)
        made_group[entry["group_id"]] = group.pk
    for entry in plan.new_classes:
        cls = AssetClass(group_id=made_group.get(entry["group_id"], entry["group_id"]), name=entry["name"])
        cls.full_clean()
        cls.save()
        made_class[(entry["group_id"], entry["name"].lower())] = cls
    for entry in plan.new_items:
        fld = Field.objects.get(key=entry["field_key"], active=True)
        last = ValueListItem.objects.filter(value_list_id=fld.value_list_id).aggregate(m=Max("order"))["m"] or 0
        ValueListItem.objects.create(value_list_id=fld.value_list_id, value=entry["value"], order=last + 1)
    for entry in plan.new_manufacturers:
        Manufacturer.objects.get_or_create(name=entry["name"], defaults={"needs_review": True})
    # codes (the client's own, new ones only)
    for entry in plan.new_codes:
        if entry["kind"] == "group":
            ClientClassCode.objects.create(
                client_id=site.client_id, class_group_id=made_group.get(entry["owner"], entry["owner"]), code=entry["code"])
        else:
            owner = entry["owner"]
            cls_id = owner if isinstance(owner, int) else made_class[owner].pk
            ClientClassCode.objects.create(client_id=site.client_id, asset_class_id=cls_id, code=entry["code"])
    _save_aliases(run, answers)

    # locations, left to right
    # Rows were validated in memory by `analyse` (the same ValueCleaner rules as clean_values, container barcode
    # rule included), so locations and assets go in as batches with their audit entries (brief 4.4, 9.17).
    existing = {(loc.level1, loc.level2, loc.level3, loc.level4): loc.pk for loc in Location.objects.filter(site=site)}
    fresh = list(dict.fromkeys(p.levels for p in plan.kept if p.levels not in existing))
    made = create_locations(site.pk, fresh, user=user)
    created = [loc.pk for loc in made]
    location_id = {**existing, **{levels: loc.pk for levels, loc in zip(fresh, made)}}

    # assets
    assets = create_assets(
        [(site.pk, location_id[p.levels], p.class_id if p.class_id else made_class[p.new_class].pk, p.values,
          p.rate_variant) for p in plan.kept],
        user=user,
    )
    asset_ids = [a.pk for a in assets]
    advance_site_counter(site)
    ref_of = {p.number: a.asset_ref for p, a in zip(plan.kept, assets)}
    barcode_changes = [{"row": n, "asset_ref": ref_of[n], "old": old, "new": new} for n, old, new in plan.barcode_changes]

    cells_of = {x.number: x.cells for x in sheet.rows}
    skipped = [
        {"number": r.number, "values": [cells_of[r.number].get(h) or "" for h in sheet.headings], "why": _why(r)}
        for r in plan.error_rows
    ]
    run.status = ImportRun.Status.IMPORTED
    run.imported_at = timezone.now()
    run.asset_ids = asset_ids
    run.created_location_ids = created
    run.created_class_ids = sorted(c.pk for c in made_class.values())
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
