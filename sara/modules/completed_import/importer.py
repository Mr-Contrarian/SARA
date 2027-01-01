"""Reading a contractor's completed workbook and its work order number sheet (stage 4a5-1 brief 2.5, 3, 7).

Pure functions over a sheet read through register_import's api: they decide what the preview shows and what is
handed to returns.api.stage_rows. Lookups are loaded once per call, never per row.
"""
from __future__ import annotations

import re
from datetime import date

from django.core.exceptions import ValidationError

from sara.core import fields as core_fields
from sara.core.models import Asset, Frequency

NO_DATE = "Enter the date the round was serviced."
NO_INITIALS = "Map a column to Tech initials."
MAP_VALUES = "Map every result value first."
ONE_COPY = "A completed workbook needs a round with one copy."
NO_COPY = "Plan and allocate the round first."
NO_SITE_REF_FIELD = "Set up a site asset ref field first (Setup > Fields, role Site asset ref)."
def no_site_ref_heading(label: str) -> str:
    return f"Map one column to {label}: it matches rows to assets."
NO_NUMBER = {"", "na", "n/a", "-"}
UNMATCHED_SHOWN = 20

_MONTHS = re.compile(r"^\s*(\d+)\s*(?:months?|monthly|mths?|mo|m)\b", re.IGNORECASE)
_ANNUAL = re.compile(r"^\s*(?:annual|annually|yearly)\b", re.IGNORECASE)


# ---- numbers sheet (2.5, 7.6) --------------------------------------------------------------------

def frequency_months(text: str, by_code: dict[str, int]) -> int | None:
    """The months a sheet's frequency text means: a code (case-insensitive), a leading `<n> month(s)`,
    `<n> monthly` or `<n>M`, or annual / annually / yearly (12). None when it means nothing."""
    value = (text or "").strip()
    if not value:
        return None
    if value.lower() in by_code:
        return by_code[value.lower()]
    found = _MONTHS.match(value)
    if found:
        return int(found.group(1))
    if _ANNUAL.match(value):
        return 12
    return None


def number_text(value) -> str:
    """A sheet cell as a work order number: NA, N/A, - and blank mean no number."""
    value = (value or "").strip()
    return "" if value.lower() in NO_NUMBER else value


def read_numbers(sheet, cols: dict, rows: list[dict]):
    """Match the numbers sheet lines to the round's grid rows.

    `cols` maps subsystem, frequency, client and (optional) contractor to headings; `rows` is
    work_order_rules.api.round_number_rows. Returns (changes, lines, problems, notes): changes is
    {rule_id: {"client_wo", "contractor_wo"?}}, lines the preview rows, problems the blocking messages
    (`Two numbers for <subsystem> <frequency>.`: the rule's subsystem name and frequency code), notes the
    `No rule for ...` lines, which are listed but do not block. With problems nothing is to be saved."""
    months = {f.code.lower(): f.months for f in Frequency.objects.all()}
    code_months = {f.code: f.months for f in Frequency.objects.all()}
    by_key: dict[tuple[str, int], list[dict]] = {}
    for r in rows:
        by_key.setdefault((r["subsystem"].strip().lower(), code_months.get(r["frequency"])), []).append(r)
    changes, lines, problems, notes, seen = {}, [], [], [], {}
    for row in sheet.rows:
        subsystem = (row.cells.get(cols["subsystem"]) or "").strip()
        freq_text = (row.cells.get(cols["frequency"]) or "").strip()
        if not subsystem and not freq_text:
            continue
        label = f"{subsystem} {freq_text}".strip()
        wanted = frequency_months(freq_text, months)
        hits = by_key.get((subsystem.lower(), wanted), []) if wanted is not None else []
        client = number_text(row.cells.get(cols["client"]))
        contractor = number_text(row.cells.get(cols["contractor"])) if cols.get("contractor") else None
        if not hits:
            notes.append(f"No rule for {label}.")
            lines.append({"number": row.number, "text": label, "client_wo": client, "contractor_wo": contractor,
                          "matched": False})
            continue
        for hit in hits:
            if hit["rule_id"] in seen:
                message = f"Two numbers for {hit['subsystem']} {hit['frequency']}."
                if message not in problems:
                    problems.append(message)
                continue
            seen[hit["rule_id"]] = row.number
            change = {"client_wo": client}
            if contractor is not None:
                change["contractor_wo"] = contractor
            changes[hit["rule_id"]] = change
        lines.append({"number": row.number, "text": label, "client_wo": client, "contractor_wo": contractor,
                      "matched": True})
    return changes, lines, problems, notes


# ---- completed workbook (3) ----------------------------------------------------------------------

def distinct_values(sheet, heading: str) -> list[str]:
    """Every distinct non-blank value of a column, trimmed, first spelling kept, case-insensitive."""
    seen, out = set(), []
    for row in sheet.rows:
        value = (row.cells.get(heading) or "").strip()
        if value and value.lower() not in seen:
            seen.add(value.lower())
            out.append(value)
    return out


def site_asset_refs(site_id: int) -> dict[str, dict]:
    """{lower site ref: {asset_ref, asset_id}} of the site's active assets, loaded once."""
    field = core_fields.field_for_role("site_ref")
    if field is None:
        return {}
    out = {}
    for pk, asset_ref, ref in Asset.objects.filter(site_id=site_id, status=Asset.Status.ACTIVE).values_list(
            "pk", "asset_ref", f"values__{field.key}"):
        if ref and str(ref).strip():
            out.setdefault(str(ref).strip().lower(), {"asset_ref": asset_ref, "asset_id": pk})
    return out


def parse_service_date(value: str) -> date:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        raise ValidationError(NO_DATE) from None


def build_rows(sheet, *, column_keys: dict[str, str], site_ref_heading: str, value_map: dict[str, str],
               service_date: str, default_initials: str, site_id: int, copy_asset_ids: set[int]):
    """Turn the sheet into the rows `returns.api.stage_rows` takes, plus the preview counts.

    column_keys: {heading: copy column key} of the mapped columns. value_map: {lower source: result word}.
    Raises ValidationError with the first refusal. Returns (rows, summary)."""
    keys = list(column_keys.values())
    if "tech_initials" not in keys:
        raise ValidationError(NO_INITIALS)
    site_ref = core_fields.field_for_role("site_ref")
    if site_ref is None:
        raise ValidationError(NO_SITE_REF_FIELD)
    derived = not site_ref_heading
    if derived:  # the heading mapped to the site asset ref field is the match key (4a5-2 brief 3.3)
        site_ref_heading = next((h for h, k in column_keys.items() if k == site_ref.key and h in sheet.headings), "")
    if not site_ref_heading or site_ref_heading not in sheet.headings:
        raise ValidationError(no_site_ref_heading(site_ref.label))
    served = parse_service_date(service_date) if service_date else None
    if served is None:
        raise ValidationError(NO_DATE)
    result_heading = next((h for h, k in column_keys.items() if k == "result"), None)
    gaps = [v for v in distinct_values(sheet, result_heading) if v.lower() not in value_map] if result_heading else []
    if gaps:
        raise ValidationError(MAP_VALUES)
    by_ref = site_asset_refs(site_id)
    rows, summary = [], {"read": 0, "matched": 0, "new": 0, "skipped": 0, "unmatched": [], "other_site_asset": 0}
    for row in sheet.rows:
        summary["read"] += 1
        cells = {key: (row.cells.get(heading) or "").strip() for heading, key in column_keys.items()}
        if not any(cells.values()):
            summary["skipped"] += 1
            continue
        if cells.get("result"):
            cells["result"] = value_map[cells["result"].lower()]
            if not cells.get("tech_initials") and default_initials:
                cells["tech_initials"] = default_initials.strip()
            if not cells.get("date_serviced"):
                cells["date_serviced"] = served.isoformat()
        else:
            cells.setdefault("date_serviced", "")
        ref_text = (row.cells.get(site_ref_heading) or "").strip()
        asset = by_ref.get(ref_text.lower()) if ref_text else None
        if asset is not None:
            if derived:
                cells.pop(site_ref.key, None)  # matched: the register's own value stays (no change to compare)
            summary["matched" if asset["asset_id"] in copy_asset_ids else "other_site_asset"] += 1
            rows.append({"number": row.number, "ref": asset["asset_ref"], "cells": cells})
        else:
            summary["new"] += 1
            if ref_text:
                cells[site_ref.key] = ref_text
                if len(summary["unmatched"]) < UNMATCHED_SHOWN:
                    summary["unmatched"].append(ref_text)
            rows.append({"number": row.number, "ref": "", "cells": cells})
    return rows, summary
