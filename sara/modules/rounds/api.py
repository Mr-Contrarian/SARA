"""Public interface of Sheet Designer and Round Generator. Other modules use only this file and events.py."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from sara.core.models import (
    Asset,
    ClassGroup,
    Contract,
    Field,
    Frequency,
    Location,
    Round,
    SeverityScale,
    Site,
    Technician,
)

from sara.core.filenames import safe_name

from . import workbook
from .models import CORE_KEYS, CORE_LABELS, ROUND_ENTRY_KEYS, ROUND_INFO_KEYS, CopyAsset, SheetTemplate, TemplateField, WorkbookCopy
from .normalise import workbook_to_json as _workbook_to_json
from sara.modules.work_order_rules.api import (
    covered_pairs, covered_subsystems, create_round_numbers, delete_round_numbers,
)

ALLOCATE_BY = ("all", "subsystem", "level1", "assets")
BY_SYNONYMS = {"building": "level1"}
REQUIRED_KEYS = ("result", "tech_initials", "date_serviced")


def _active_field_keys() -> list[str]:
    return list(Field.objects.filter(active=True).order_by("order", "key").values_list("key", flat=True))


def column_keys() -> list[str]:
    """The 13 core column keys in default order, then the key of every active Field (order, key)."""
    return list(CORE_KEYS) + _active_field_keys()


def create_copy(round_id: int, copy_number: int) -> int:
    """Create a workbook copy of a round (issued, version 1). Returns its id.

    Used by other modules' tests and by later stages' services; one copy number per round.
    """
    copy = WorkbookCopy(round_id=round_id, copy_number=copy_number)
    copy.full_clean()
    copy.save()
    return copy.pk


@transaction.atomic
def default_template(contract_id: int) -> int:
    """The contract's active SheetTemplate id; creates 'Default' v1 when none exists.

    Columns: core keys 1-7, every active Field, core keys 8-13. Labels blank, none read-only.
    """
    existing = SheetTemplate.objects.filter(contract_id=contract_id, active=True).first()
    if existing:
        return existing.pk
    tpl = SheetTemplate.objects.create(contract_id=contract_id, name="Default", version=1, active=True)
    keys = list(CORE_KEYS[:7]) + _active_field_keys() + list(CORE_KEYS[7:])
    for order, key in enumerate(keys, start=1):
        TemplateField.objects.create(
            template=tpl, key=key, label="", order=order, required=key in REQUIRED_KEYS,
            # the client's own ID is not for technicians to type (brief 3.2); the information columns are SARA's (4a9)
            read_only=key == "client_asset_id" or key in ROUND_INFO_KEYS,
        )
    return tpl.pk


def plan_round(
    site_id: int,
    contract_id: int,
    period_label: str,
    frequency_codes: list[str],
    planned_start: date | None = None,
    planned_end: date | None = None,
) -> int:
    """Create a planned Round of one contract at a site with the given frequencies. Returns its id.
    The contract must belong to the site's client."""
    site_client = Site.objects.filter(pk=site_id).values_list("client_id", flat=True).first()
    contract_client = Contract.objects.filter(pk=contract_id).values_list("client_id", flat=True).first()
    if site_client is None or contract_client is None:
        raise ValidationError("Unknown site or contract.")
    if site_client != contract_client:
        raise ValidationError({"contract": "The contract belongs to a different client than the site."})
    freqs = list(Frequency.objects.filter(code__in=frequency_codes))
    missing = sorted(set(frequency_codes) - {f.code for f in freqs})
    if missing:
        raise ValidationError(f"unknown frequency: {', '.join(missing)}")
    if planned_start and planned_end and planned_end < planned_start:
        raise ValidationError("Planned end is before the planned start.")
    with transaction.atomic():
        rnd = Round.objects.create(
            site_id=site_id, contract_id=contract_id, period_label=period_label, planned_start=planned_start, planned_end=planned_end
        )
        rnd.frequencies.set(freqs)
        create_round_numbers(rnd.pk)
    return rnd.pk


def numbers_locked(round_id: int) -> bool:
    """True once any copy of the round is imported (a return is approved): its work order numbers are fixed."""
    return WorkbookCopy.objects.filter(round_id=round_id, status=WorkbookCopy.Status.IMPORTED).exists()


def _clean_list(values) -> list[str]:
    return [str(v).strip() for v in (values or []) if str(v).strip()]


def allocate(round_id: int, copies: list[dict]) -> list[int]:
    """Split the assets this round covers over workbook copies. Replaces any existing copies.

    An asset is covered when the round's contract has a rule for its class and location in one of the
    round's frequencies on the planned start (today when blank); other assets of the site are not in
    any copy and raise no gap.

    Each dict: {"technicians": [initials], "by": "all"|"subsystem"|"level1"|"assets", "values": [...]}.
    "building" is accepted for "level1" and stored as "level1".
    Raises ValidationError for gaps, overlaps, unknown names and rounds that are no longer planned.
    """
    rnd = Round.objects.select_related("site").get(pk=round_id)
    if rnd.status != Round.Status.PLANNED:
        raise ValidationError(f"Round is already issued (status: {rnd.status}); copies can no longer change.")

    all_assets = list(
        Asset.objects.filter(site=rnd.site, status=Asset.Status.ACTIVE).select_related(
            "location", "asset_class__group"
        )
    )
    on = rnd.planned_start or date.today()
    freq_ids = list(rnd.frequencies.values_list("pk", flat=True))
    covered_cache: dict[tuple[int, int], bool] = {}

    def is_covered(a):
        key = (a.asset_class_id, a.location_id)
        if key not in covered_cache:
            covered_cache[key] = bool(covered_pairs(
                rnd.site_id, [key], freq_ids, on, contract_id=rnd.contract_id))
        return covered_cache[key]

    assets = [a for a in all_assets if is_covered(a)]
    by_ref = {a.asset_ref: a for a in assets}
    site_buildings = set(Location.objects.filter(site=rnd.site).values_list("level1", flat=True))
    covered_ids = covered_subsystems(rnd.site_id, freq_ids, on, contract_id=rnd.contract_id)
    known_subsystems = set(ClassGroup.objects.filter(pk__in=covered_ids).values_list("name", flat=True))
    known_techs = {t.initials: t for t in Technician.objects.all()}

    unknown = {"technician": set(), "subsystem": set(), "level 1": set(), "asset ref": set(), "by": set()}
    plan = []  # (technician objects, chosen asset ids, by, values)
    for spec in copies:
        by = spec.get("by", "all")
        by = BY_SYNONYMS.get(by, by) if isinstance(by, str) else by
        values = [] if by == "all" else _clean_list(spec.get("values"))
        techs = []
        for ini in _clean_list(spec.get("technicians")):
            if ini in known_techs:
                techs.append(known_techs[ini])
            else:
                unknown["technician"].add(ini)
        if by not in ALLOCATE_BY:
            unknown["by"].add(str(by))
            plan.append((techs, set(), by, values))
            continue
        if by == "all":
            chosen = {a.pk for a in assets}
        elif by == "subsystem":
            unknown["subsystem"].update(v for v in values if v not in known_subsystems)
            chosen = {a.pk for a in assets if a.asset_class.subsystem.name in values}
        elif by == "level1":
            unknown["level 1"].update(v for v in values if v not in site_buildings)
            chosen = {a.pk for a in assets if a.location.level1 in values}
        else:
            unknown["asset ref"].update(v for v in values if v not in by_ref)
            chosen = {by_ref[v].pk for v in values if v in by_ref}
        plan.append((techs, chosen, by, values))

    problems = [f"unknown {what}: {', '.join(sorted(vals))}" for what, vals in unknown.items() if vals]  # "unknown level 1: X"
    if problems:
        raise ValidationError(problems)

    counts: dict[int, int] = {}
    for _techs, chosen, _by, _values in plan:
        for pk in chosen:
            counts[pk] = counts.get(pk, 0) + 1
    ref_of = {a.pk: a.asset_ref for a in assets}
    twice = sorted(ref_of[pk] for pk, n in counts.items() if n > 1)
    none = sorted(ref_of[pk] for pk in ref_of if pk not in counts)
    problems = []
    if none:
        problems.append("Assets not in any copy: " + ", ".join(none))
    if twice:
        problems.append("Assets in more than one copy: " + ", ".join(twice))
    if problems:
        raise ValidationError(problems)

    with transaction.atomic():
        rnd.copies.all().delete()
        ids = []
        for number, (techs, chosen, by, values) in enumerate(plan, start=1):
            copy = WorkbookCopy.objects.create(
                round=rnd, copy_number=number, allocation={"by": by, "values": values}
            )
            copy.technicians.set(techs)
            CopyAsset.objects.bulk_create([CopyAsset(copy=copy, asset_id=pk) for pk in sorted(chosen)])
            ids.append(copy.pk)
    return ids


def file_name(copy: WorkbookCopy, version: int | None = None) -> str:
    """`<site code>_<contract number or id>_<period label>_copy<n>_v<version>.xlsx`, spaces and `/`
    replaced by `-`."""
    v = copy.version if version is None else version
    rnd = copy.round
    raw = (f"{rnd.site.code}_{rnd.contract.number or rnd.contract_id}_{rnd.period_label}"
           f"_copy{copy.copy_number}_v{v}.xlsx")
    return safe_name(raw.replace(" ", "-").replace("/", "-"))


def generate(copy_id: int) -> bytes:
    """Build the copy's workbook, store it, and return its bytes. A re-generation bumps the version."""
    copy = WorkbookCopy.objects.select_related("round__site", "round__contract").get(pk=copy_id)
    if copy.status == WorkbookCopy.Status.IMPORTED:
        raise ValidationError("Copy is imported")
    if copy.status == WorkbookCopy.Status.VOID:
        raise ValidationError("Copy is void")
    if copy.returns.filter(status="staged").exists():  # reverse link of returns.Return; no import of returns
        raise ValidationError(f"Copy {copy.copy_number} has a return waiting for review. Approve or reject it first.")
    contract = copy.round.contract
    if not SeverityScale.objects.filter(contract=contract).exists():
        raise ValidationError("Contract has no severity scale: set one up before issuing workbooks.")

    template = SheetTemplate.objects.filter(contract=contract, active=True).first()
    if template is None:
        template = SheetTemplate.objects.get(pk=default_template(contract.pk))
    missing = template.missing_locked_keys()
    if missing:
        raise ValidationError([f"The field '{k}' cannot be hidden." for k in missing])

    version = copy.version if copy.generated_at is None else copy.version + 1
    now = timezone.now().replace(microsecond=0)
    data, checksum, _text = workbook.build(copy, template, version, now)

    with transaction.atomic():
        copy.version = version
        copy.checksum = checksum
        copy.generated_at = now
        copy.status = WorkbookCopy.Status.ISSUED
        copy.file.save(file_name(copy, version), ContentFile(data), save=False)
        copy.save()
        if copy.round.status == Round.Status.PLANNED:
            copy.round.status = Round.Status.ISSUED
            copy.round.save(update_fields=["status", "updated_at"])
    return data


def workbook_to_json(data: bytes) -> dict:
    """Normalise a round workbook into stable plain data (spec 11b.3)."""
    return _workbook_to_json(data)


def delete_site_rounds(site_id: int) -> int:
    """Delete a site's rounds with their copies, children first; returns the rounds removed.

    Refused (ProtectedError) while results or defects still depend on a round: remove those first.
    """
    CopyAsset.objects.filter(copy__round__site_id=site_id).delete()
    WorkbookCopy.objects.filter(round__site_id=site_id).delete()
    delete_round_numbers(site_id)
    count, _ = Round.objects.filter(site_id=site_id).delete()
    return count


# -- reading a returned workbook back (stage 3b-2 brief 13.2) ------------------------------------
ENTRY_KEYS = ROUND_ENTRY_KEYS


def row_checksum(asset_ref: str, pairs: list[tuple[str, str]]) -> str:
    """The row checksum the generator writes in column B (`pairs` are the pre-filled `(key, text)`)."""
    return workbook.row_checksum(asset_ref, pairs)


def cell_text(value) -> str:
    """A cell value as the generator writes it into the checksum: None -> '', dates -> YYYY-MM-DD,
    numbers as plain normalised decimals, anything else `str`."""
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float, Decimal)):
        d = Decimal(str(value))
        if not d.is_finite():
            return str(value)
        text = format(d.normalize(), "f")
        return "0" if text in ("-0", "") else text
    return str(value)


def core_label(key: str) -> str:
    """The default label of a core column (spec 5a.5); "" for level columns and non-core keys."""
    return CORE_LABELS.get(key, "")


def copy_info(copy_id: int) -> dict:
    """What the import needs to know about a copy: identity, state, the issued file's bytes and the
    columns of the template in use."""
    copy = WorkbookCopy.objects.select_related("round__site", "round__contract").get(pk=copy_id)
    contract = copy.round.contract
    template = SheetTemplate.objects.filter(contract=contract, active=True).first()
    columns = []
    if template is not None:
        columns = [
            {"key": f.key, "label": f.label, "read_only": f.read_only, "required": f.required}
            for f in template.shown_fields(contract)
        ]
    data = b""
    if copy.file:
        copy.file.open("rb")
        try:
            data = copy.file.read()
        finally:
            copy.file.close()
    return {
        "round_id": copy.round_id, "copy_number": copy.copy_number, "status": copy.status,
        "version": copy.version, "checksum": copy.checksum, "generated_at": copy.generated_at,
        "site_id": copy.round.site_id, "site_code": copy.round.site.code, "contract_id": copy.round.contract_id,
        "period_label": copy.round.period_label, "file": data, "columns": columns,
        "template_version": template.version if template else None,
    }


def copy_asset_ids(copy_id: int) -> set[int]:
    return set(CopyAsset.objects.filter(copy_id=copy_id).values_list("asset_id", flat=True))


def add_copy_asset(copy_id: int, asset_id: int) -> None:
    CopyAsset.objects.get_or_create(copy_id=copy_id, asset_id=asset_id)


def open_copies() -> list[dict]:
    """Copies that can take an upload (issued or returned, with a workbook), as {id, label}."""
    copies = WorkbookCopy.objects.filter(status__in=["issued", "returned"]).exclude(file="").select_related(
        "round__site", "round__contract").order_by("round__site__code", "round__contract__number",
                                                    "round__period_label", "copy_number")
    return [{"id": c.pk, "label": f"{c.round} copy {c.copy_number}"}
            for c in copies]


def round_copies(round_id: int) -> list[dict]:
    """The round's copies that are not void, as {id, copy_number, status, generated} ordered by copy number
    (the completed import needs a round with one copy; stage 4a5-1 brief 7.12)."""
    return [
        {"id": c.pk, "copy_number": c.copy_number, "status": c.status, "generated": bool(c.file)}
        for c in WorkbookCopy.objects.filter(round_id=round_id).exclude(status=WorkbookCopy.Status.VOID).order_by(
            "copy_number")]


def round_info(round_id: int) -> dict:
    """{id, label, site_id, site_code, client_id, contract_id, status} of a round."""
    rnd = Round.objects.select_related("site").get(pk=round_id)
    return {"id": rnd.pk, "label": str(rnd), "site_id": rnd.site_id, "site_code": rnd.site.code,
            "client_id": rnd.site.client_id, "contract_id": rnd.contract_id, "status": rnd.status}


def set_copy_status(copy_id: int, status: str) -> None:
    """Set a copy's status and keep the round's status in step (the round rules stay here).

    returned: an issued round becomes returned. issued (a rejected return): a returned round goes back
    to issued when no copy of it is still returned. imported: the round is approved once every copy that
    is not void is imported."""
    if status not in WorkbookCopy.Status.values:
        raise ValidationError(f"Unknown copy status: {status}")
    copy = WorkbookCopy.objects.select_related("round").get(pk=copy_id)
    copy.status = status
    copy.save(update_fields=["status", "updated_at"])
    rnd = copy.round
    siblings = rnd.copies.exclude(status=WorkbookCopy.Status.VOID)
    new = rnd.status
    if status == WorkbookCopy.Status.RETURNED and rnd.status == Round.Status.ISSUED:
        new = Round.Status.RETURNED
    elif status == WorkbookCopy.Status.ISSUED and rnd.status == Round.Status.RETURNED:
        if not rnd.copies.filter(status=WorkbookCopy.Status.RETURNED).exists():
            new = Round.Status.ISSUED
    elif status == WorkbookCopy.Status.IMPORTED:
        if siblings.exists() and not siblings.exclude(status=WorkbookCopy.Status.IMPORTED).exists():
            new = Round.Status.APPROVED
    if new != rnd.status:
        rnd.status = new
        rnd.save(update_fields=["status", "updated_at"])


def round_assets(round_id: int) -> dict:
    """What the reports need to work out what a round had due: {"site_id", "contract_id", "on", "frequency_ids", "assets":
    [{asset_id, class_id, location_id}], "copies_open"} over the copies that are not void (planned start, else today)."""
    from datetime import date

    rnd = Round.objects.get(pk=round_id)
    rows = CopyAsset.objects.filter(copy__round_id=round_id).exclude(copy__status="void").select_related("asset")
    seen, assets = set(), []
    for row in rows.order_by("asset__asset_ref"):
        if row.asset_id not in seen:
            seen.add(row.asset_id)
            assets.append({"asset_id": row.asset_id, "class_id": row.asset.asset_class_id,
                           "location_id": row.asset.location_id})
    return {"site_id": rnd.site_id, "contract_id": rnd.contract_id, "on": rnd.planned_start or date.today(),
            "frequency_ids": list(rnd.frequencies.values_list("pk", flat=True)), "assets": assets,
            "copies_open": rnd.copies.exclude(status__in=["imported", "void"]).count()}
