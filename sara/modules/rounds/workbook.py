"""Builds one round workbook, format 3 (stage 3b-1 brief section 4, on the 2b-2 brief section 4). No macros, no VBA, no formulas in data cells.

Names, positions and formulas here are a format contract: Stage 3 reads these files back.
"""
from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill, Protection
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.workbook.protection import WorkbookProtection
from openpyxl.worksheet.datavalidation import DataValidation

from sara.core import capture
from sara.core.models import (
    DEFAULT_CAPTURE_MISSING_TEXT, Asset, AssetClass, ClassGroup, CompanyDetails, Defect, Field, Location, Manufacturer,
    SeverityLevel, Technician,
)
from sara.modules.class_library.api import list_task_lists
from sara.modules.work_order_rules.api import covered_group_frequencies, covered_pairs, covered_subsystems

from .models import CORE_LABELS, LEVEL_KEYS, ROUND_ENTRY_KEYS, ROUND_INFO_KEYS

SARA_FORMAT = "3"
BLANK_ROWS = 50
FIRST_ROW = 3
NO_TASK_LIST = "No task list set up - ask the coordinator"
BAD_TITLE_CHARS = "[]:*?/\\"
CORE_FIELD_KEYS = set(CORE_LABELS)

RESULTS = [
    "Pass",
    "Fail - defect raised",
    "Not tested - no access",
    "Not tested - other",
    "Removed",
    "New asset",
]

NEW_ASSET_HELP = "  New asset - the asset is not on the sheet; use it on a blank row (see below)."

HELP_LINES = [
    "How to fill in this workbook",
    "",
    "Each sheet is one subsystem. Each row is one asset. Fill in only the white cells; grey cells are locked.",
    "",
    "Result: choose one value from the list for every asset you looked at.",
    "  Pass - the asset was tested and works.",
    "  Fail - defect raised: fill in the defect description, severity and labour required (or Needs inspection = Yes).",
    "  Not tested - no access - you could not get to the asset (locked room, site restriction).",
    "  Not tested - other - you could not test it for any other reason; say why in Notes.",
    "  Removed - the asset is no longer there. This is the only way to remove an asset.",
    NEW_ASSET_HELP,
    "",
    "To add a new asset: use the first empty row at the bottom of the right subsystem sheet. Fill in the location,",
    "asset class and what you know about the asset, then set Result to New asset.",
    "A location not in the list: type it in and choose Yes. Your coordinator confirms it when the workbook comes back.",
    "",
    "To raise a defect: set Result to Fail - defect raised, then fill in the defect description, the defect severity and the labour required. If you cannot estimate the labour on site, set Needs inspection to Yes.",
    "",
    "Parent barcode: if the asset is inside a cabinet, rack or panel, pick or type that container's barcode.",
    "Use the filter buttons in row 2 to show one location and find a container's barcode.",
    "",
    "Also fill in your tech initials and the date serviced on every row you complete.",
    "Two technicians on one asset: type both sets of initials joined with /, for example AB/CD.",
    "",
    "Do not delete rows or sheets. A deleted row counts as not reported.",
    "",
    "The Tasks sheet lists the checks to carry out for each asset class.",
    "The Tasks sheet lists only the work your work orders cover. Use its filter buttons to show one subsystem or class.",
]

CAPTURE_HELP = [
    "",
    "Shaded cells: a detail this asset is still missing in SARA. The cell is light yellow and carries a comment; fill it in on site.",
    "The Open defects column is read-only. It lists the defects still open on the asset",
    "(D number, status, description): check them while you are there.",
]
CAPTURE_FILL = PatternFill("solid", start_color="FFF2CC", end_color="FFF2CC")  # the same on every sheet
LIVE_DEFECTS = (Defect.Status.OPEN, Defect.Status.QUOTED, Defect.Status.APPROVED, Defect.Status.RECTIFIED)

NEW_LOCATION_TITLE = "New location"
NEW_LOCATION_MESSAGE = (
    "This location is not in SARA yet. Choose Yes to keep it; the coordinator confirms new locations on import."
)

DATE_FORMAT = "yyyy-mm-dd"
WIDE_ROLES = ("description", "notes")


def sheet_title(subsystem_name: str) -> str:
    return "".join("-" if c in BAD_TITLE_CHARS else c for c in subsystem_name)[:31]


def vl_name(value_list_key: str) -> str:
    """Defined name of a Value List's Lists column. A hyphen is not allowed in a defined name."""
    return "SARA_VL_" + value_list_key.replace("-", "_")


@dataclass
class Col:
    key: str
    label: str
    required: bool
    read_only: bool
    field: Field | None = None  # set for field-library columns
    level: int = 0  # 1-4 for level columns


def row_checksum(asset_ref: str, pairs: list[tuple[str, str]]) -> str:
    """16 hex chars of SHA-256 over the ref and the `key=value` text of each pre-filled column."""
    text = "\x1f".join([asset_ref] + [f"{k}={v}" for k, v in pairs])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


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


def _protect_sheet(ws):
    """Spec 7.6: filters allowed; sorting, inserting and deleting rows refused."""
    ws.protection.sheet = True
    ws.protection.autoFilter = False
    ws.protection.sort = True
    ws.protection.insertRows = True
    ws.protection.deleteRows = True


def _task_pairs(rnd, contract, assets):
    """(asset_class_id, frequency) pairs the Tasks sheet shows: the pairs the site's work order rules cover.

    Under `supersede` only the highest-months covered frequency of each class stays; under `each` all do."""
    freqs = {f.pk: f for f in rnd.frequencies.all()}
    items = sorted({(a.asset_class_id, a.location_id) for a in assets})
    on = rnd.planned_start or date.today()
    covered = covered_pairs(rnd.site_id, items, list(freqs), on, contract_id=rnd.contract_id)
    by_class: dict[int, list] = {}
    for class_id, freq_id in covered:
        by_class.setdefault(class_id, []).append(freqs[freq_id])
    pairs = []
    for class_id, found in by_class.items():
        found.sort(key=lambda f: (f.months, f.code))
        if contract.multi_frequency_rule == contract.MultiFrequencyRule.SUPERSEDE:
            found = found[-1:]
        pairs += [(class_id, f) for f in found]
    return pairs


class _ClassTree:
    """Subsystem roots, classes under each root, and the display names of spec 5a.1."""

    def __init__(self):
        self.groups = {g.pk: g for g in ClassGroup.objects.all()}
        self.root_of: dict[int, int] = {}
        for gid in self.groups:
            self.root_of[gid] = self._root(gid)
        self.classes_by_root: dict[int, list[AssetClass]] = {}
        for ac in AssetClass.objects.all():
            self.classes_by_root.setdefault(self.root_of[ac.group_id], []).append(ac)
        self.display: dict[int, str] = {}
        for classes in self.classes_by_root.values():
            counts: dict[str, int] = {}
            for ac in classes:
                counts[ac.name] = counts.get(ac.name, 0) + 1
            for ac in classes:
                self.display[ac.pk] = ac.name if counts[ac.name] == 1 else self._path(ac)

    def _root(self, gid):
        seen = set()
        while self.groups[gid].parent_id and gid not in seen:
            seen.add(gid)
            gid = self.groups[gid].parent_id
        return gid

    def _path(self, ac):
        """Group names below the subsystem, then the class name."""
        names, gid = [], ac.group_id
        while gid != self.root_of[gid]:
            names.append(self.groups[gid].name)
            gid = self.groups[gid].parent_id
        return " / ".join(names[::-1] + [ac.name])

    def subsystem_name(self, ac) -> str:
        return self.groups[self.root_of[ac.group_id]].name

    def root_id_by_name(self, name):
        for gid, g in self.groups.items():
            if g.parent_id is None and g.name == name:
                return gid
        return None


def _cell_and_text(field: Field, raw):
    """(cell value, checksum text) of a stored field value (brief 4.3, 4.4)."""
    if raw is None or raw == "":
        return None, ""
    if field.type == Field.Type.NUMBER:
        text = str(raw)
        d = Decimal(text)
        return (int(d) if d == d.to_integral_value() else float(d)), text
    if field.type == Field.Type.DATE:
        d = raw if isinstance(raw, date) else date.fromisoformat(str(raw))
        return d, d.isoformat()
    if field.type == Field.Type.YESNO:
        yes = raw if isinstance(raw, bool) else str(raw).strip().lower() in ("yes", "y", "true")
        text = "Yes" if yes else "No"
        return text, text
    return str(raw), str(raw)


def build(copy, template, version: int, generated_at: datetime):
    """Return (xlsx bytes, checksum, generated_at text). `copy` is a saved WorkbookCopy."""
    rnd = copy.round
    site = rnd.site
    contract = rnd.contract
    tree = _ClassTree()
    level_names = [(n or "").strip() for n in site.level_names()]
    library = {f.key: f for f in Field.objects.select_related("value_list")}
    barcode_field = Field.objects.filter(active=True, role=Field.Role.BARCODE).first()
    barcode_key = barcode_field.key if barcode_field else None

    def barcode_of(asset):
        return str((asset.values or {}).get(barcode_key, "") or "") if barcode_key else ""

    # -- the copy's assets, grouped by subsystem sheet ------------------------------------------
    assets = [ca.asset for ca in copy.copy_assets.select_related(
        "asset__location", "asset__asset_class", "asset__parent")]
    by_sub: dict[str, list] = {}
    for a in assets:
        by_sub.setdefault(tree.subsystem_name(a.asset_class), []).append(a)
    alloc = copy.allocation or {}
    freq_ids = [f.pk for f in rnd.frequencies.all()]
    on = rnd.planned_start or date.today()
    if alloc.get("by") == "subsystem":
        for name in alloc.get("values", []):
            by_sub.setdefault(name, [])
    else:  # a sheet for every subsystem the site's rules cover (brief 2.1)
        for gid in covered_subsystems(site.pk, freq_ids, on, contract_id=contract.pk):
            by_sub.setdefault(tree.groups[gid].name, [])
    sub_names = sorted(by_sub)
    for name in sub_names:
        by_sub[name].sort(key=lambda a: (
            a.location.level1, a.location.level2, a.location.level3, a.location.level4,
            tree.display[a.asset_class_id], a.asset_ref))

    applies_cache: dict[tuple[int, int], bool] = {}

    def applies(field, ac):
        k = (field.pk, ac.pk)
        if k not in applies_cache:
            applies_cache[k] = field.applies_to(ac)
        return applies_cache[k]

    # -- the template's columns, level columns first filtered by the site ------------------------
    template_cols = template.shown_fields(contract)
    shown_levels: set[int] = set()
    for k in range(1, 5):
        wanted = any(f.key == f"level{k}" for f in template_cols)
        if wanted and level_names[k - 1] and (k == 1 or (k - 1) in shown_levels):
            shown_levels.add(k)

    def columns_for(root_id) -> list[Col]:
        classes = tree.classes_by_root.get(root_id, []) if root_id is not None else []
        cols = []
        for f in template_cols:
            if f.key in LEVEL_KEYS:
                k = int(f.key[-1])
                if k in shown_levels:
                    cols.append(Col(f.key, f.label or level_names[k - 1], f.required, f.read_only, level=k))
            elif f.key in CORE_FIELD_KEYS:
                cols.append(Col(f.key, f.label or CORE_LABELS[f.key], f.required, f.read_only))
            else:
                field = library.get(f.key)
                if field is None or not field.active:
                    continue
                if not any(applies(field, ac) for ac in classes):
                    continue
                cols.append(Col(f.key, f.label or field.label, f.required, f.read_only, field=field))
        return cols

    sheet_cols = {name: columns_for(tree.root_id_by_name(name)) for name in sub_names}

    # -- the lists ----------------------------------------------------------------------------
    locs = list(Location.objects.filter(site=site))
    list_cols: list[tuple[str, list]] = [("SARA_L1", sorted({loc.level1 for loc in locs}))]
    for k in (2, 3, 4):
        if not level_names[k - 1]:
            continue
        triples = sorted({
            ("|".join(getattr(loc, f"level{j}") for j in range(1, k)), getattr(loc, f"level{k}"))
            for loc in locs if getattr(loc, f"level{k}")
        }, key=lambda p: tuple(p[0].split("|")) + (p[1],))
        list_cols.append((f"SARA_L{k}Key", [p[0] for p in triples]))
        list_cols.append((f"SARA_L{k}Val", [p[1] for p in triples]))
    for i, name in enumerate(sub_names, start=1):
        rid = tree.root_id_by_name(name)
        classes = tree.classes_by_root.get(rid, []) if rid is not None else []
        list_cols.append((f"SARA_Classes_{i}", sorted(tree.display[c.pk] for c in classes)))
    containers = sorted({
        barcode_of(a)
        for a in Asset.objects.filter(site=site, status=Asset.Status.ACTIVE, asset_class__container=True)
        if barcode_of(a)
    })
    list_cols += [
        ("SARA_Containers", containers),
        ("SARA_Manufacturers", list(Manufacturer.objects.order_by("name").values_list("name", flat=True))),
        ("SARA_Technicians", sorted(Technician.objects.values_list("initials", flat=True))),
        ("SARA_Severities", [lvl.name for lvl in SeverityLevel.objects.filter(
            scale__contract=contract).order_by("rank")]),
        ("SARA_Results", list(RESULTS)),
        ("SARA_YesNo", ["Yes", "No"]),
    ]
    if contract.defect_category_list_id:  # only a contract with a category list carries the column and its list
        list_cols.append(("SARA_DefectCategories", contract.defect_category_list.current_items()))
    used_lists: dict[str, object] = {}
    for cols in sheet_cols.values():
        for c in cols:
            f = c.field
            if f and f.type == Field.Type.LIST and f.role != Field.Role.MANUFACTURER and f.value_list_id:
                used_lists[f.value_list.key] = f.value_list
    for key in sorted(used_lists):
        list_cols.append((vl_name(key), used_lists[key].current_items()))

    rules = capture.Rules(site.client_id)
    missing_text = CompanyDetails.load().capture_missing_text or DEFAULT_CAPTURE_MISSING_TEXT
    to_fill = {a.pk: rules.missing_keys(a) for a in assets}
    live: dict[int, list] = {}
    for d in Defect.objects.filter(asset__in=assets, status__in=LIVE_DEFECTS).order_by("pk"):
        live.setdefault(d.asset_id, []).append(f"D{d.pk} {d.get_status_display().lower()}: {d.description}")

    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = "SARA"
    sheet_rows: dict[str, list] = {}

    # -- subsystem sheets ---------------------------------------------------------------------
    unlocked = Protection(locked=False)
    head_fill = PatternFill("solid", start_color="DDDDDD", end_color="DDDDDD")
    for idx, name in enumerate(sub_names, start=1):
        ws = wb.create_sheet(sheet_title(name))
        _protect_sheet(ws)
        cols = sheet_cols[name]
        col_of = {c.key: 3 + i for i, c in enumerate(cols)}
        rows = by_sub[name]
        last = FIRST_ROW + len(rows) + BLANK_ROWS - 1
        last_col = 2 + len(cols)

        _put(ws, 1, 1, "asset_ref")
        _put(ws, 1, 2, "row_checksum")
        _put(ws, 2, 1, "Asset ref")
        _put(ws, 2, 2, "Checksum")
        for c in cols:
            _put(ws, 1, col_of[c.key], c.key)
            _put(ws, 2, col_of[c.key], c.label + (" *" if c.required else ""))
        for ci in range(1, last_col + 1):
            cell = ws.cell(row=2, column=ci)
            cell.font = Font(bold=True)
            cell.fill = head_fill
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[1].hidden = True
        ws.column_dimensions["A"].hidden = True
        ws.column_dimensions["B"].hidden = True
        for c in cols:
            wide = c.key in ("defect_description", "tech_notes") or (c.field is not None and c.field.role in WIDE_ROLES)
            ws.column_dimensions[get_column_letter(col_of[c.key])].width = 40 if wide else max(14, len(c.label) + 4)
        ws.freeze_panes = "C3"

        sheet_rows[ws.title] = []
        for r, asset in enumerate(rows, start=FIRST_ROW):
            loc = asset.location
            ac = asset.asset_class
            pairs, locked_cols = [], set()
            for c in cols:
                text, value = "", None
                if c.level:
                    value = getattr(loc, f"level{c.level}") or None
                    text = value or ""
                elif c.key == "subsystem":
                    value = text = name
                elif c.key == "asset_class":
                    value = text = tree.display[ac.pk]
                elif c.key == "parent_barcode":
                    value = (barcode_of(asset.parent) if asset.parent_id else "") or None
                    text = value or ""
                elif c.key == "rate_variant":
                    value = asset.rate_variant or None
                    text = value or ""
                elif c.key == "open_defects":
                    value = "\n".join(live.get(asset.pk, [])) or None
                    text = value or ""
                elif c.field is not None:
                    if applies(c.field, ac):
                        value, text = _cell_and_text(c.field, (asset.values or {}).get(c.field.key))
                    else:
                        locked_cols.add(c.key)
                if c.key not in ROUND_ENTRY_KEYS:
                    pairs.append((c.key, text))
                if value is not None:
                    _put(ws, r, col_of[c.key], value)
                if c.read_only or c.key in ROUND_INFO_KEYS:
                    locked_cols.add(c.key)
                if c.key in to_fill[asset.pk] and value is None:
                    cell = ws.cell(row=r, column=col_of[c.key])
                    cell.fill = CAPTURE_FILL
                    cell.comment = Comment(missing_text, "SARA")  # 4a12 A4: the setting under Company details
            chk = row_checksum(asset.asset_ref, pairs)
            _put(ws, r, 1, asset.asset_ref)
            _put(ws, r, 2, chk)
            sheet_rows[ws.title].append([asset.asset_ref, chk])
            for c in cols:
                if c.key != "subsystem" and c.key not in locked_cols:
                    ws.cell(row=r, column=col_of[c.key]).protection = unlocked
        for r in range(FIRST_ROW + len(rows), last + 1):
            if "subsystem" in col_of:
                _put(ws, r, col_of["subsystem"], name)
            for c in cols:
                if c.key != "subsystem" and c.key not in ROUND_INFO_KEYS:
                    ws.cell(row=r, column=col_of[c.key]).protection = unlocked
        for r in range(FIRST_ROW, last + 1):
            for c in cols:
                if c.key == "date_serviced" or (c.field is not None and c.field.type == Field.Type.DATE):
                    ws.cell(row=r, column=col_of[c.key]).number_format = DATE_FORMAT
        ws.auto_filter.ref = f"A2:{get_column_letter(last_col)}{last}"

        def add_dv(key, formula, dv_type="list", operator=None, formula2=None, style="stop", title=None, message=None):
            letter = get_column_letter(col_of[key])
            dv = DataValidation(type=dv_type, formula1=formula, formula2=formula2, operator=operator,
                                allow_blank=True, showErrorMessage=True, errorStyle=style,
                                errorTitle=title, error=message)
            dv.add(f"{letter}{FIRST_ROW}:{letter}{last}")
            ws.add_data_validation(dv)

        def letter_of(k):
            return get_column_letter(col_of[f"level{k}"])

        def dependent(k):
            ref = "&\"|\"&".join(f"{letter_of(j)}{FIRST_ROW}" for j in range(1, k))
            val, key = f"SARA_L{k}Val", f"SARA_L{k}Key"
            return f"OFFSET(INDEX({val},MATCH({ref},{key},0)),0,0,COUNTIF({key},{ref}),1)"

        for c in cols:
            if c.level == 1:  # a location found on site is typed in: warn, never refuse (spec 9.7)
                add_dv(c.key, "SARA_L1", style="warning", title=NEW_LOCATION_TITLE, message=NEW_LOCATION_MESSAGE)
            elif c.level:
                add_dv(c.key, dependent(c.level), style="warning", title=NEW_LOCATION_TITLE,
                       message=NEW_LOCATION_MESSAGE)
            elif c.key == "asset_class":
                add_dv(c.key, f"SARA_Classes_{idx}")
            elif c.key == "parent_barcode":
                add_dv(c.key, "SARA_Containers", style="warning")
            elif c.key == "result":
                add_dv(c.key, "SARA_Results")
            elif c.key == "defect_severity":
                add_dv(c.key, "SARA_Severities")
            elif c.key == "defect_category":
                add_dv(c.key, "SARA_DefectCategories")
            elif c.key == "defect_needs_inspection":
                add_dv(c.key, "SARA_YesNo")
            elif c.key == "tech_initials":
                add_dv(c.key, "SARA_Technicians", style="warning")  # AB/CD for two technicians
            elif c.key == "date_serviced":
                add_dv(c.key, "DATE(2000,1,1)", "date", "greaterThanOrEqual")
            elif c.field is not None:
                f = c.field
                if f.type == Field.Type.LIST:
                    name_ = "SARA_Manufacturers" if f.role == Field.Role.MANUFACTURER else vl_name(f.value_list.key)
                    if f.role == Field.Role.MANUFACTURER:  # any typed make is accepted (spec 13, stage 4b)
                        add_dv(c.key, name_, style="warning", title="Make not in the register",
                               message="That make is not in the register. Check the spelling; it is accepted as typed.")
                    else:
                        add_dv(c.key, name_)
                elif f.type == Field.Type.YESNO:
                    add_dv(c.key, "SARA_YesNo")
                elif f.type == Field.Type.DATE:
                    add_dv(c.key, "DATE(1900,1,1)", "date", "greaterThanOrEqual")
                elif f.type == Field.Type.NUMBER:
                    add_dv(c.key, "-999999999999", "decimal", "between", formula2="999999999999")

    # -- Tasks --------------------------------------------------------------------------------
    ws = wb.create_sheet("Tasks")
    _protect_sheet(ws)  # filter buttons allowed, as on the data sheets
    for c, h in enumerate(["Subsystem", "Asset class", "Frequency", "Step", "Task"], start=1):
        cell = ws.cell(row=1, column=c, value=h)
        cell.font = Font(bold=True)
    for letter, width in zip("ABCDE", (24, 30, 12, 8, 80)):
        ws.column_dimensions[letter].width = width
    classes_by_id = {a.asset_class_id: a.asset_class for a in assets}
    pairs_all = _task_pairs(rnd, contract, assets)
    # classes with no assets on this copy, under a subsystem it has a sheet for: every frequency a rule names
    rule_pairs = covered_group_frequencies(site.pk, freq_ids, on, contract_id=contract.pk)
    freqs_by_id = {f.pk: f for f in rnd.frequencies.all()}
    for name in sub_names:
        root_id = tree.root_id_by_name(name)
        for ac in (tree.classes_by_root.get(root_id, []) if root_id is not None else []):
            if ac.pk in classes_by_id:
                continue
            chain = {ac.group_id, *(g.pk for g in tree.groups[ac.group_id].ancestors())}
            found = sorted({freqs_by_id[f] for g, f in rule_pairs if g in chain}, key=lambda f: (f.months, f.code))
            if contract.multi_frequency_rule == contract.MultiFrequencyRule.SUPERSEDE:
                found = found[-1:]
            if found:
                classes_by_id[ac.pk] = ac
                pairs_all += [(ac.pk, f) for f in found]
    lists = {(d["asset_class_id"], d["frequency_id"]): d["tasks"]
             for d in list_task_lists(list(classes_by_id), site_id=rnd.site_id)}
    task_rows = []  # (subsystem, class display, months, code, step, task)
    for class_id, fr in pairs_all:
        cls = classes_by_id[class_id]
        head = (tree.subsystem_name(cls), tree.display[class_id], fr.months, fr.code)
        tasks = lists.get((class_id, fr.pk)) or []
        if not tasks:
            task_rows.append(head + (None, NO_TASK_LIST))
        for step, task in enumerate(tasks, start=1):
            task_rows.append(head + (step, task))
    task_rows.sort(key=lambda r: (r[0], r[1], r[2], r[4] or 0))
    for row, (sub_name, shown, _months, code, step, task) in enumerate(task_rows, start=2):
        _put(ws, row, 1, sub_name)
        _put(ws, row, 2, shown)
        _put(ws, row, 3, code)
        _put(ws, row, 4, step)
        _put(ws, row, 5, task)
    ws.auto_filter.ref = f"A1:E{max(len(task_rows) + 1, 1)}"

    # -- Help ---------------------------------------------------------------------------------
    ws = wb.create_sheet("Help")
    _protect(ws)
    ws.column_dimensions["A"].width = 120
    help_lines = list(HELP_LINES)
    cond_field = next((c.field for cols in sheet_cols.values() for c in cols if c.key == "condition" and c.field), None)
    if cond_field is not None and cond_field.help_text:  # brief 4a4 section 10.1 / 11.4
        help_lines.insert(help_lines.index(NEW_ASSET_HELP) + 1, f"Condition: {cond_field.help_text}")
    if any(c.key == "open_defects" for cols in sheet_cols.values() for c in cols):
        at = help_lines.index("Do not delete rows or sheets. A deleted row counts as not reported.")
        help_lines[at:at] = CAPTURE_HELP[1:] + [""]
    for i, line in enumerate(help_lines, start=1):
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
