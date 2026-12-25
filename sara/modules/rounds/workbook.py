"""Builds one round workbook (stage 2 brief, section 4). No macros, no VBA, no formulas in data cells.

Names, positions and formulas here are a format contract: Stage 3 reads these files back.
"""
from __future__ import annotations

import hashlib
import io
import json
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.workbook.protection import WorkbookProtection
from openpyxl.worksheet.datavalidation import DataValidation

from sara.core.models import (
    AssetClass, ClassGroup, Location, Manufacturer, SeverityLevel, Technician, ValueList,
)
from sara.modules.class_library.api import list_task_lists

SARA_FORMAT = "1"
BLANK_ROWS = 50
FIRST_ROW = 3
NO_TASK_LIST = "No task list set up - ask the coordinator"
BAD_TITLE_CHARS = "[]:*?/\\"

RESULTS = [
    "Pass",
    "Fail - defect raised",
    "Not tested - no access",
    "Not tested - other",
    "Removed",
    "New asset",
]
CONDITIONS = ["Good", "Fair", "Poor"]

# The 11 attributes covered by row_checksum, in the briefed order.
CHECKSUM_ATTRS = [
    "building", "level", "area", "subsystem", "asset_class", "description",
    "manufacturer", "model", "serial", "barcode", "rate_variant",
]

WIDE_KEYS = {"description": 40, "defect_description": 40, "notes": 40}

HELP_LINES = [
    "How to fill in this workbook",
    "",
    "Each sheet is one subsystem. Each row is one asset. Fill in only the white cells; grey cells are locked.",
    "",
    "Result: choose one value from the list for every asset you looked at.",
    "  Pass - the asset was tested and works.",
    "  Fail - defect raised - the asset was tested and has a fault. Also fill in the defect description and the defect severity.",
    "  Not tested - no access - you could not get to the asset (locked room, site restriction).",
    "  Not tested - other - you could not test it for any other reason; say why in Notes.",
    "  Removed - the asset is no longer there. This is the only way to remove an asset.",
    "  New asset - the asset is not on the sheet; use it on a blank row (see below).",
    "",
    "To add a new asset: use the first empty row at the bottom of the right subsystem sheet. Fill in the building,",
    "level, area, asset class and what you know about the asset, then set Result to New asset.",
    "",
    "To raise a defect: set Result to Fail - defect raised, then fill in the defect description and the defect severity.",
    "",
    "Also fill in your tech initials and the date serviced on every row you complete.",
    "",
    "Do not delete rows or sheets. A deleted row counts as not reported.",
    "",
    "The Tasks sheet lists the checks to carry out for each asset class.",
]


def _conditions() -> list[str]:
    """The condition dropdown: current items of Value List `condition` (spec 5a.3)."""
    vl = ValueList.objects.filter(key="condition").first()
    return vl.current_items() if vl else list(CONDITIONS)


def sheet_title(subsystem_name: str) -> str:
    return "".join("-" if c in BAD_TITLE_CHARS else c for c in subsystem_name)[:31]


def row_checksum(asset_ref: str, attrs: dict) -> str:
    text = "\x1f".join([asset_ref] + [attrs[k] or "" for k in CHECKSUM_ATTRS])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def asset_attrs(asset) -> dict:
    loc = asset.location
    return {
        "building": loc.level1,
        "level": loc.level2,
        "area": loc.level3,
        "subsystem": asset.asset_class.subsystem.name,
        "asset_class": asset.asset_class.name,
        "description": str(asset.value("description")),
        "manufacturer": str(asset.value("manufacturer")),
        "model": str(asset.value("model")),
        "serial": str(asset.value("serial")),
        "barcode": str(asset.value("barcode")),
        "rate_variant": asset.rate_variant,
    }


def _put(ws, row, col, value):
    """Write a value; empty becomes an empty cell and text is never turned into a formula."""
    if value is None or value == "":
        return None
    cell = ws.cell(row=row, column=col, value=value)
    if isinstance(value, str) and cell.data_type == "f":
        cell.data_type = "s"
    return cell


def _protect(ws):
    ws.protection.sheet = True  # no password set


def _applied_frequencies(rnd, contract):
    freqs = sorted(rnd.frequencies.all(), key=lambda f: (f.months, f.code))
    if contract.multi_frequency_rule == contract.MultiFrequencyRule.SUPERSEDE and freqs:
        return [freqs[-1]]
    return freqs


def _site_lists(site):
    locs = list(Location.objects.filter(site=site))
    buildings = sorted({loc.level1 for loc in locs})
    level_pairs = sorted({(loc.level1, loc.level2) for loc in locs if loc.level2})
    area_pairs = sorted({(loc.level1, loc.level3) for loc in locs if loc.level3})
    return buildings, level_pairs, area_pairs


def build(copy, template, version: int, generated_at: datetime):
    """Return (xlsx bytes, checksum, generated_at text). `copy` is a saved WorkbookCopy."""
    rnd = copy.round
    site = rnd.site
    contract = site.contract

    # -- the copy's assets, grouped by subsystem sheet ------------------------------------------
    assets = [ca.asset for ca in copy.copy_assets.select_related(
        "asset__location", "asset__asset_class__group")]
    by_sub: dict[str, list] = {}
    for a in assets:
        by_sub.setdefault(a.asset_class.subsystem.name, []).append((a, asset_attrs(a)))
    alloc = copy.allocation or {}
    if alloc.get("by") == "subsystem":
        for name in alloc.get("values", []):
            by_sub.setdefault(name, [])
    sub_names = sorted(by_sub)
    for name in sub_names:
        by_sub[name].sort(key=lambda p: (p[1]["building"], p[1]["level"], p[1]["area"],
                                         p[1]["asset_class"], p[0].asset_ref))

    fields = [f for f in template.fields.order_by("order", "id") if not f.hidden]
    col_of = {f.key: 3 + i for i, f in enumerate(fields)}
    building_col = get_column_letter(col_of["building"])

    # -- the lists ----------------------------------------------------------------------------
    buildings, level_pairs, area_pairs = _site_lists(site)
    severities = [lvl.name for lvl in SeverityLevel.objects.filter(scale__contract=contract).order_by("order")]
    list_cols: list[tuple[str, list]] = [
        ("SARA_Buildings", buildings),
        ("SARA_LevelKey", [p[0] for p in level_pairs]),
        ("SARA_LevelVal", [p[1] for p in level_pairs]),
        ("SARA_AreaKey", [p[0] for p in area_pairs]),
        ("SARA_AreaVal", [p[1] for p in area_pairs]),
    ]
    for i, name in enumerate(sub_names, start=1):
        sub = ClassGroup.objects.filter(name=name, parent__isnull=True).first()
        classes = (
            list(AssetClass.objects.filter(group_id__in={sub.pk} | sub.descendant_ids())
                 .order_by("name").values_list("name", flat=True))
            if sub else []
        )
        list_cols.append((f"SARA_Classes_{i}", classes))
    list_cols += [
        ("SARA_Manufacturers", list(Manufacturer.objects.order_by("name").values_list("name", flat=True))),
        ("SARA_Technicians", sorted(Technician.objects.values_list("initials", flat=True))),
        ("SARA_Severities", severities),
        ("SARA_Results", list(RESULTS)),
        ("SARA_Conditions", _conditions()),
    ]

    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "SARA"
    sheet_rows: dict[str, list] = {}
    used_titles: set[str] = set()

    # -- subsystem sheets ---------------------------------------------------------------------
    for idx, name in enumerate(sub_names, start=1):
        title = sheet_title(name)
        ws = wb.create_sheet(title)
        used_titles.add(ws.title)
        _protect(ws)
        rows = by_sub[name]
        last = FIRST_ROW + len(rows) + BLANK_ROWS - 1

        _put(ws, 1, 1, "asset_ref")
        _put(ws, 1, 2, "row_checksum")
        _put(ws, 2, 1, "Asset ref")
        _put(ws, 2, 2, "Checksum")
        for f in fields:
            _put(ws, 1, col_of[f.key], f.key)
            _put(ws, 2, col_of[f.key], f.label + (" *" if f.required else ""))
        head_fill = PatternFill("solid", start_color="DDDDDD", end_color="DDDDDD")
        for c in range(1, 3 + len(fields)):
            cell = ws.cell(row=2, column=c)
            cell.font = Font(bold=True)
            cell.fill = head_fill
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[1].hidden = True
        ws.column_dimensions["A"].hidden = True
        ws.column_dimensions["B"].hidden = True
        for f in fields:
            width = WIDE_KEYS.get(f.key, max(14, len(f.label) + 4))
            ws.column_dimensions[get_column_letter(col_of[f.key])].width = width
        ws.freeze_panes = "C3"

        sheet_rows[ws.title] = []
        for r, (asset, attrs) in enumerate(rows, start=FIRST_ROW):
            chk = row_checksum(asset.asset_ref, attrs)
            _put(ws, r, 1, asset.asset_ref)
            _put(ws, r, 2, chk)
            for f in fields:
                if f.key in attrs:
                    _put(ws, r, col_of[f.key], attrs[f.key])
            sheet_rows[ws.title].append([asset.asset_ref, chk])
        for r in range(FIRST_ROW + len(rows), last + 1):
            if "subsystem" in col_of:
                _put(ws, r, col_of["subsystem"], name)

        unlocked = Protection(locked=False)
        for r in range(FIRST_ROW, last + 1):
            for f in fields:
                cell = ws.cell(row=r, column=col_of[f.key])
                if f.key != "subsystem":
                    cell.protection = unlocked
                if f.key == "date_serviced":
                    cell.number_format = "yyyy-mm-dd"

        def add_dv(key, formula, dv_type="list", operator=None):
            if key not in col_of:
                return
            letter = get_column_letter(col_of[key])
            dv = DataValidation(type=dv_type, formula1=formula, operator=operator, allow_blank=True,
                                showErrorMessage=True, errorStyle="stop")
            dv.add(f"{letter}{FIRST_ROW}:{letter}{last}")
            ws.add_data_validation(dv)

        def dependent(val, key):
            ref = f"{building_col}{FIRST_ROW}"
            return (f"OFFSET(INDEX({val},MATCH({ref},{key},0)),0,0,COUNTIF({key},{ref}),1)")

        add_dv("building", "SARA_Buildings")
        add_dv("level", dependent("SARA_LevelVal", "SARA_LevelKey"))
        add_dv("area", dependent("SARA_AreaVal", "SARA_AreaKey"))
        add_dv("asset_class", f"SARA_Classes_{idx}")
        add_dv("manufacturer", "SARA_Manufacturers")
        add_dv("result", "SARA_Results")
        add_dv("condition", "SARA_Conditions")
        add_dv("defect_severity", "SARA_Severities")
        add_dv("tech_initials", "SARA_Technicians")
        add_dv("date_serviced", "DATE(2000,1,1)", dv_type="date", operator="greaterThanOrEqual")

    # -- Tasks --------------------------------------------------------------------------------
    ws = wb.create_sheet("Tasks")
    _protect(ws)
    for c, h in enumerate(["Asset class", "Frequency", "Step", "Task"], start=1):
        cell = ws.cell(row=1, column=c, value=h)
        cell.font = Font(bold=True)
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 8
    ws.column_dimensions["D"].width = 80
    classes_present = {}
    for a in assets:
        classes_present[a.asset_class_id] = a.asset_class
    ordered = sorted(classes_present.values(), key=lambda c: (c.subsystem.name, c.name))
    lists = {(d["asset_class_id"], d["frequency_id"]): d["tasks"]
             for d in list_task_lists([c.pk for c in ordered])}
    freqs = _applied_frequencies(rnd, contract)
    row = 2
    for cls in ordered:
        for fr in freqs:
            tasks = lists.get((cls.pk, fr.pk)) or []
            if not tasks:
                _put(ws, row, 1, cls.name)
                _put(ws, row, 2, fr.code)
                _put(ws, row, 4, NO_TASK_LIST)
                row += 1
                continue
            for step, task in enumerate(tasks, start=1):
                _put(ws, row, 1, cls.name)
                _put(ws, row, 2, fr.code)
                _put(ws, row, 3, step)
                _put(ws, row, 4, task)
                row += 1

    # -- Help ---------------------------------------------------------------------------------
    ws = wb.create_sheet("Help")
    _protect(ws)
    ws.column_dimensions["A"].width = 120
    for i, line in enumerate(HELP_LINES, start=1):
        _put(ws, i, 1, line)
    ws["A1"].font = Font(bold=True, size=14)

    # -- Lists --------------------------------------------------------------------------------
    ws = wb.create_sheet("Lists")
    for c, (name, values) in enumerate(list_cols, start=1):
        for r, v in enumerate(values, start=1):
            _put(ws, r, c, v)
        letter = get_column_letter(c)
        end = max(len(values), 1)
        wb.defined_names[name] = DefinedName(name, attr_text=f"Lists!${letter}$1:${letter}${end}")
    ws.sheet_state = "veryHidden"

    # -- Meta ---------------------------------------------------------------------------------
    generated_text = generated_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {
        "round_id": rnd.pk,
        "copy_number": copy.copy_number,
        "workbook_version": version,
        "template_version": template.version,
        "sheets": sheet_rows,
    }
    checksum = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    meta = [
        ("sara_format", SARA_FORMAT),
        ("round_id", str(rnd.pk)),
        ("site_code", site.code),
        ("period_label", rnd.period_label),
        ("copy_number", str(copy.copy_number)),
        ("workbook_version", str(version)),
        ("template_version", str(template.version)),
        ("technicians", ",".join(sorted(copy.technicians.values_list("initials", flat=True)))),
        ("frequencies", ",".join(f.code for f in sorted(rnd.frequencies.all(), key=lambda f: (f.months, f.code)))),
        ("generated_at", generated_text),
        ("checksum", checksum),
    ]
    ws = wb.create_sheet("Meta")
    for i, (k, v) in enumerate(meta, start=1):
        _put(ws, i, 1, k)
        _put(ws, i, 2, v)
    ws.sheet_state = "veryHidden"

    wb.security = WorkbookProtection(lockStructure=True)
    wb.active = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), checksum, generated_text
