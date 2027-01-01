"""What each returned row means (stage 3b-2 brief 4.3 and 4.4, clarifications 5 to 9).

`evaluate(ret)` is pure: it reads the staged rows, the register and the resolutions already given, and
returns one RowEval per row with the exceptions found and the plan approval would carry out. The same
function runs at upload, after each resolution and again at approval, so they cannot disagree.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from django.core.exceptions import ValidationError

from sara.core import fields as core_fields
from sara.core.models import (
    Asset, AssetClass, AssetClassAlias, ClassGroup, Field, Frequency, Location, Manufacturer,
    ManufacturerAlias, Round, SeverityLevel, Technician,
)
import sara.modules.rounds.api as rounds_api
import sara.modules.work_order_rules.api as rules_api

from . import reader
from .models import ReturnRow, RoundResult

RESULTS = {v.lower(): v for v in RoundResult.Result.values}
PASS, FAIL, REMOVED, NEW = (
    RoundResult.Result.PASS, RoundResult.Result.FAIL, RoundResult.Result.REMOVED, RoundResult.Result.NEW_ASSET)
LEVEL_KEYS = ("level1", "level2", "level3", "level4")

# kind -> (allowed actions, rank in the 4.4 table)
KINDS = {
    "unknown_asset": ["skip_row"],
    "duplicate_row": ["skip_row"],
    "read_only_changed": ["accept"],
    "bad_value": ["skip_row"],
    "new_location": ["accept", "pick", "skip_row"],
    "unknown_class": ["pick", "skip_row"],
    "class_changed": ["accept", "skip_row"],
    "unknown_manufacturer": ["pick", "skip_row"],
    "missing_required": ["skip_row"],
    "unknown_initials": ["accept", "skip_row"],
    "defect_on_pass": ["accept", "skip_row"],
    "parent_unresolved": ["accept", "skip_row"],
    "child_elsewhere": ["accept"],
    "container_has_children": ["accept", "skip_row"],
    "duplicate_value": ["skip_row"],
    "no_result": ["accept", "skip_row"],
    "no_work_order": ["accept", "skip_row"],
    "not_billable": ["accept"],
}
RANK = {k: i for i, k in enumerate(KINDS)}

# kind -> (pattern the bare message must match, key); {col} is the exception's column key. Kinds not listed, or a
# message that does not match, group by the bare message itself.
_LOOK_ALIKE = {
    "unknown_asset": (re.compile(r"^asset .+ is not on this copy\.$"), "is not on this copy"),
    "duplicate_row": (re.compile(r"^asset .+ appears twice;"), "appears twice"),
    "duplicate_value": (re.compile(r"^.+ is also on row .+\.$"), "{col}|duplicate"),
    "read_only_changed": (re.compile(r"^.+ is read-only; the change to '.*' will not be applied\.$"),
                          "{col}|read-only"),
    "parent_unresolved": (re.compile(r"^parent barcode .+ is not a container on this site\.$"), "parent unresolved"),
    "container_has_children": (re.compile(r"^\d+ active assets are inside this container\.$"),
                               "container has children"),
}


def look_alike_key(kind: str, bare_message: str, column_key: str = "") -> str:
    """What makes two exceptions look alike for `Also apply to n like this`: the message with its per-row part
    (asset ref, barcode, count, the new value) dropped. Where the value is the decision the message stays whole."""
    rule = _LOOK_ALIKE.get(kind)
    if rule and rule[0].match(bare_message):
        return rule[1].format(col=column_key)
    return bare_message
RETIRED_ACTIONS = ["skip_row", "accept"]  # all a stored exception of a kind no check raises any more offers
_providers = None  # (entries, {kind: callable}) after first use


def providers():
    """Registered exception providers (spec 11a.7), merged into KINDS and RANK at first use, never at import.

    Returns [(kind, check)] in registry order. A provider entry is {"kind", "actions", "check"} where check
    is a dotted path to `check(row: dict) -> list[{kind, message, column}]` (see core/registry.py)."""
    global _providers
    if _providers is None:
        from django.utils.module_loading import import_string

        from sara.core import registry

        found = []
        for entry in registry.exception_providers():
            KINDS.setdefault(entry["kind"], list(entry["actions"]))
            RANK.setdefault(entry["kind"], len(RANK))
            found.append(import_string(entry["check"]))
        _providers = found
    return _providers


def rank(kind) -> int:
    """Rank of a stored exception kind; a retired kind (none raises it any more) sorts after every known kind."""
    providers()
    return RANK.get(kind, len(RANK))


def actions_for(kind) -> list[str]:
    """What may be done to a stored exception: its kind's actions, or skip/accept for a retired kind."""
    providers()
    return list(KINDS[kind]) if kind in KINDS else list(RETIRED_ACTIONS)


@dataclass
class Finding:
    kind: str
    message: str  # without the "{sheet} row {row}: " prefix
    column: str = ""  # row-1 key of the cell the finding is about; blank for the whole row


@dataclass
class RowEval:
    row: ReturnRow
    findings: list = field(default_factory=list)
    asset: Asset | None = None
    class_id: int | None = None
    levels: tuple | None = None          # the four level texts the asset ends up at (None: unknown yet)
    location_id: int | None = None       # an existing location, or None when it must be created
    create_location: bool = False
    set_values: dict = field(default_factory=dict)
    clear_values: list = field(default_factory=list)
    rate_variant: str | None = None
    parent_barcode: str | None = None    # None = unchanged
    changes: list = field(default_factory=list)
    class_changed: bool = False
    result: str = ""
    initials: str = ""
    technician_ids: list = field(default_factory=list)
    date_serviced: date | None = None
    notes: str = ""
    evidence: dict = field(default_factory=dict)
    frequency_ids: list = field(default_factory=list)
    work_orders: list = field(default_factory=list)  # (frequency_id, rule_id)
    defect: dict | None = None
    alias: tuple | None = None           # (written text, manufacturer id) to save as an alias
    barcode: str = ""


class AssetTexts:
    """An asset's current value for a column key as the text a workbook cell would hold (stage 4a5-1 7.2, 7.3).

    Used both to compare a completed workbook with the register and to decide `checksum_ok` when staging."""

    def __init__(self):
        self.groups = {g.pk: g for g in ClassGroup.objects.all()}
        barcode = core_fields.field_for_role("barcode")
        self.barcode_key = getattr(barcode, "key", None)
        self.field_keys = set(Field.objects.filter(active=True).values_list("key", flat=True))

    def class_path(self, ac):
        names, gid = [], ac.group_id
        while self.groups[gid].parent_id:
            names.append(self.groups[gid].name)
            gid = self.groups[gid].parent_id
        return " / ".join(names[::-1] + [ac.name])

    def root_title(self, ac):
        gid = ac.group_id
        while self.groups[gid].parent_id:
            gid = self.groups[gid].parent_id
        return reader.sheet_title(self.groups[gid].name)

    def of(self, asset, keys):
        out = {}
        for key in keys:
            if key in LEVEL_KEYS:
                out[key] = (getattr(asset.location, key) if asset.location_id else "") or ""
            elif key == "asset_class":
                out[key] = self.class_path(asset.asset_class)
            elif key == "parent_barcode":
                parent = asset.parent if asset.parent_id else None
                out[key] = str((parent.values or {}).get(self.barcode_key, "")) if parent and self.barcode_key else ""
            elif key == "rate_variant":
                out[key] = asset.rate_variant or ""
            elif key in self.field_keys:
                value = (asset.values or {}).get(key)
                out[key] = "" if value is None else rounds_api.cell_text(value)
        return out


class Ctx:
    def __init__(self, ret):
        self.ret = ret
        self.completed = ret.source == ret.Source.COMPLETED
        self.texts = AssetTexts() if self.completed else None
        site_ref = core_fields.field_for_role("site_ref")
        self.site_ref_key = getattr(site_ref, "key", None)
        info = self.info = rounds_api.copy_info(ret.copy_id)
        self.round = Round.objects.select_related("site", "contract").get(pk=info["round_id"])
        self.site = self.round.site
        self.contract = self.round.contract
        self.columns = {c["key"]: c for c in info["columns"]}
        self.at = info["generated_at"]
        self.copy_assets = rounds_api.copy_asset_ids(ret.copy_id)
        self.fields = {f.key: f for f in Field.objects.filter(active=True)}
        # one cleaner for the whole return: fields, lists, manufacturers and unique values are read once, not per row
        self.cleaner = core_fields.ValueCleaner(
            client_id=self.contract.client_id, at=self.at, bulk=True, site_id=self.site.pk)
        self.barcode_key = getattr(core_fields.field_for_role("barcode"), "key", None)
        self.mfr_key = getattr(core_fields.field_for_role("manufacturer"), "key", None)
        self.freqs = list(self.round.frequencies.order_by("months"))
        self.supersede = self.contract.multi_frequency_rule == self.contract.MultiFrequencyRule.SUPERSEDE
        self.levels = {s.name.lower(): s for s in SeverityLevel.objects.filter(scale__contract=self.contract)}
        # the contract's defect categories, {lower-case: value}; empty when the contract has no list (stage 4a5-2 4)
        self.categories = {v.lower(): v for v in self.contract.defect_category_list.current_items()} \
            if self.contract.defect_category_list_id else {}
        self.techs = {t.initials.lower(): t for t in Technician.objects.all()}
        self.locations = {
            (l.level1, l.level2, l.level3, l.level4): l for l in Location.objects.filter(site=self.site)}
        self.location_by_id = {l.pk: l for l in self.locations.values()}
        # classes under each subsystem root: lookup tables
        groups = {g.pk: g for g in ClassGroup.objects.all()}
        self.groups = groups
        self.root_of = {}
        for gid in groups:
            g = gid
            while groups[g].parent_id:
                g = groups[g].parent_id
            self.root_of[gid] = g
        self.root_by_title = {reader.sheet_title(groups[g].name): g for g in set(self.root_of.values())}
        self.classes = list(AssetClass.objects.select_related("group"))
        self.class_by_id = {c.pk: c for c in self.classes}
        aliases = {}
        for a in AssetClassAlias.objects.all():
            aliases.setdefault(a.alias.strip().lower(), []).append(a.asset_class_id)
        self.class_aliases = aliases
        self.issued = {}
        if info["file"] and not self.completed:
            for s in reader.read_sheets(reader.load(info["file"])):
                self.issued[s.title] = {r.ref: r.cells for r in s.rows if r.ref}

    def label(self, key):
        c = self.columns.get(key)
        if c and c["label"]:
            return c["label"]
        if key in LEVEL_KEYS:
            return getattr(self.site, f"level{key[-1]}_name") or key
        if rounds_api.core_label(key):
            return rounds_api.core_label(key)
        return self.fields[key].label if key in self.fields else key

    def class_path(self, ac):
        names, gid = [], ac.group_id
        while self.groups[gid].parent_id:
            names.append(self.groups[gid].name)
            gid = self.groups[gid].parent_id
        return " / ".join(names[::-1] + [ac.name])

    def classes_under(self, root_id):
        return [c for c in self.classes if self.root_of[c.group_id] == root_id]

    def match_class(self, root_id, text):
        """Exact name, display path or alias (case-insensitive) of a class under the subsystem."""
        wanted = text.strip().lower()
        if not wanted or wanted == "other":
            return None
        under = self.classes_under(root_id)
        for hit in (
            [c for c in under if self.class_path(c).lower() == wanted],
            [c for c in under if c.name.lower() == wanted],
            [c for c in under if c.pk in set(self.class_aliases.get(wanted, []))],
        ):
            if len(hit) == 1:
                return hit[0]
        return None

    def class_display(self, ac):
        return self.class_path(ac)

    def location_of(self, levels):
        return self.locations.get(tuple(levels) + ("",) * (4 - len(levels)))


def _text(cells, key):
    return (cells.get(key) or "").strip()


def _parse_date(text):
    try:
        return date.fromisoformat(text.strip()[:10])
    except ValueError:
        return None


def _bad(ctx, key, value, col=""):
    label = ctx.label(key)
    return Finding("bad_value", f"{label}: '{value}' is not a valid {label}.", col)


def _field_message(ctx, key, fld, text, msg):
    """The bad_value text for a field value the cleaner refused (`msg` is the cleaner's own message)."""
    label = ctx.label(key)
    if msg.startswith(label) or msg.startswith(fld.label) or " is already used by " in msg:
        return msg
    return f"{label}: '{text}' is not a valid {label}."


def refusals(ctx, row, given) -> list[str]:
    """What the import's checks would refuse in `given` ({column key: new text}) for `row`, as the messages the import
    raises (without the "sheet row n: " prefix). Same tests as `_row`: result, date, severity and every field value
    through the cleaner. Blank values are never refused (a blank removes the value). Unknown manufacturers and
    initials are exceptions with their own resolutions, not refusals (stage 4a5-1e 1.1)."""
    out = []

    def refuse(message):
        if message not in out:
            out.append(message)

    is_new = row.kind == ReturnRow.Kind.NEW
    for key, text in given.items():
        text = (text or "").strip()
        if not text:
            continue
        if key == "result":
            found = RESULTS.get(text.lower(), "")
            if not found or (is_new and found == REMOVED):
                refuse(_bad(ctx, key, text).message)
        elif key == "date_serviced":
            if _parse_date(text) is None:
                refuse(_bad(ctx, key, text).message)
        elif key == "defect_severity":
            if ctx.levels.get(text.lower()) is None:
                refuse(_bad(ctx, key, text).message)
        elif key == "defect_category" and ctx.categories and text.lower() not in ctx.categories:
            refuse(_bad(ctx, key, text).message)
    asset = row.asset if row.asset_id else None
    ac = asset.asset_class if asset is not None else (_class_for(ctx, row, {})[0] if is_new else None)
    if ac is None:
        return out
    for key, text in given.items():
        fld = ctx.fields.get(key)
        text = (text or "").strip()
        if fld is None or not text or key in rounds_api.ENTRY_KEYS:
            continue
        if key == ctx.mfr_key and fld.role == Field.Role.MANUFACTURER:
            continue
        try:
            ctx.cleaner.clean(ac, {key: text}, asset.pk if asset else None)
        except ValidationError as e:
            for msg in e.messages:
                refuse(_field_message(ctx, key, fld, text, msg))
    return out


LABOUR_KEYS = ("defect_labour", "defect_needs_inspection")


def fix_keys(kind, column_key, message) -> list[str]:
    """The columns a coordinator may fill in to clear a missing_required or bad_value exception on the review page
    (stage 4a5-1e 2.1 and 2.2). The labour finding names two columns (`_labour_or_inspection`)."""
    if kind not in ("missing_required", "bad_value") or not column_key:
        return []
    if kind == "missing_required" and column_key == LABOUR_KEYS[0] and message.endswith("to Yes."):
        return list(LABOUR_KEYS)
    return [column_key]


def evaluate(ret) -> list[RowEval]:
    providers()
    ctx = Ctx(ret)
    rows = list(ret.rows.select_related("asset__location", "asset__asset_class", "asset__parent").order_by("id"))
    res = {}
    prefixes = {r.id: f"{r.sheet} row {r.row_number}: " for r in rows}
    for e in ret.exceptions.all():
        bare = e.message
        if e.row_id in prefixes and bare.startswith(prefixes[e.row_id]):
            bare = bare[len(prefixes[e.row_id]):]
        res.setdefault(e.row_id, {})[(e.kind, bare)] = e
    sheet_keys = {}
    if ctx.completed:  # the keys the columns were mapped to, not the contractor's file (7.2)
        for row in rows:
            sheet_keys[row.sheet] = list(ret.sheet_keys)
    else:
        for s in reader.read_sheets(reader.load(_file_bytes(ret))):
            sheet_keys[s.title] = s.keys
    # Prepass: barcodes of new rows whose class is a container (a child may name one of them).
    new_containers = {}
    for row in rows:
        if row.kind == ReturnRow.Kind.NEW and ctx.barcode_key:
            ac = _class_for(ctx, row, res.get(row.id, {}))[0]
            code = _text(row.cells, ctx.barcode_key)
            if ac is not None and ac.container and code:
                new_containers.setdefault(code.lower(), row.id)
    seen_unique = {}
    out = []
    for row in rows:
        out.append(_row(ctx, row, res.get(row.id, {}), sheet_keys.get(row.sheet, []), new_containers, seen_unique, out))
    return out


def _file_bytes(ret):
    ret.file.open("rb")
    try:
        return ret.file.read()
    finally:
        ret.file.close()


def _class_for(ctx, row, rows_res):
    """(class, finding) for a new row or a changed class on an existing one; the pick wins."""
    root = ctx.root_by_title.get(row.sheet)
    text = _text(row.cells, "asset_class")
    if root is None:
        return None, None
    ac = ctx.match_class(root, text)
    if ac is not None:
        return ac, None
    msg = f"class '{text}' is not a class of {ctx.groups[root].name}."
    picked = rows_res.get(("unknown_class", msg))
    if picked is not None and picked.resolution == "pick" and picked.picked_id in ctx.class_by_id:
        return ctx.class_by_id[picked.picked_id], Finding("unknown_class", msg)
    return None, Finding("unknown_class", msg)


def _row(ctx, row, rres, keys, new_containers, seen_unique, done):
    ev = RowEval(row)
    cells = row.cells
    f = ev.findings

    def add(kind, message, column=""):
        f.append(Finding(kind, message, column))

    def resolution(kind, message):
        e = rres.get((kind, message))
        return e.resolution if e else ""

    def col(key):
        return key if key in keys else ""
    ev.asset = row.asset
    info_ref = cells.get("asset_ref", "")
    if row.kind == ReturnRow.Kind.BLANK and row.asset_id is None and not info_ref:
        return ev
    if info_ref and row.asset_id is None:
        add("unknown_asset", f"asset {info_ref} is not on this copy.")
        return ev
    if cells.get("_duplicate"):
        add("duplicate_row", f"asset {info_ref} appears twice; this row is ignored unless you accept it instead.")
        return ev
    if row.kind == ReturnRow.Kind.BLANK:
        return ev
    asset = row.asset
    is_new = row.kind == ReturnRow.Kind.NEW
    if is_new:
        issued = {}
    elif ctx.completed:  # compared with the register as it is now, not the issued workbook (7.2)
        issued = ctx.texts.of(asset, keys)
    else:
        issued = ctx.issued.get(row.sheet, {}).get(asset.asset_ref, {})
    changed_row = row.checksum_ok is False  # the checksum failed: the technician corrected a pre-filled value
    root = ctx.root_by_title.get(row.sheet)
    ev.result = ""
    levels_now = tuple(
        (getattr(asset.location, k) if asset else "") for k in LEVEL_KEYS)

    # -- which pre-filled columns carry a change ---------------------------------------------
    changed = {}
    for key in keys:
        if key in rounds_api.ENTRY_KEYS or key == "subsystem":
            continue
        new_v = _text(cells, key)
        if ctx.completed and not is_new and (not new_v or key == ctx.site_ref_key):
            continue  # a blank cell in a contractor's sheet is "not given", and the site ref is the match key
        if is_new:
            if new_v:
                changed[key] = (None, new_v)
        elif changed_row:
            old_v = _text(issued, key)
            if new_v != old_v and rounds_api.cell_text(cells.get(key)) != rounds_api.cell_text(issued.get(key)):
                changed[key] = (old_v, new_v)
    for key, (old_v, new_v) in list(changed.items()):
        cdef = ctx.columns.get(key)
        if cdef and cdef["read_only"] and not is_new:
            add("read_only_changed", f"{ctx.label(key)} is read-only; the change to '{new_v}' will not be applied.",
                col(key))
            del changed[key]

    # -- class -----------------------------------------------------------------------------
    ac = asset.asset_class if asset else None
    if is_new or "asset_class" in changed:
        found, finding = _class_for(ctx, row, rres)
        if is_new and not _text(cells, "asset_class"):
            add("missing_required", f"{ctx.label('asset_class')} is required.", col("asset_class"))
        elif finding is not None:
            f.append(Finding(finding.kind, finding.message, col("asset_class")))
        if found is not None:
            if not is_new and found.pk != asset.asset_class_id:
                ev.class_changed = True
                add("class_changed", f"class changes from {ctx.class_display(asset.asset_class)} to "
                    f"{ctx.class_display(found)}.", col("asset_class"))
                ac = found
            elif is_new:
                ac = found
    ev.class_id = ac.pk if ac else None
    if is_new and ctx.completed and row.sheet == "Unknown":  # api.UNKNOWN_SHEET: no subsystem from the file (7.2)
        add("missing_required", f"{ctx.label('subsystem')} is required.", col("subsystem"))

    # -- location --------------------------------------------------------------------------
    level_keys = [k for k in LEVEL_KEYS if k in keys]
    if is_new:
        levels = tuple(_text(cells, k) for k in LEVEL_KEYS)
    else:
        levels = tuple(_text(cells, k) if k in changed else levels_now[i] for i, k in enumerate(LEVEL_KEYS))
    if (is_new or any(k in changed for k in LEVEL_KEYS)) and any(k in changed for k in LEVEL_KEYS) or is_new:
        if not levels[0]:
            add("missing_required", f"{ctx.label('level1')} is required.", col("level1"))
        else:
            gap = next((i for i in range(1, 4) if levels[i] and not levels[i - 1]), None)
            if gap is not None:
                add("bad_value", f"{ctx.label(LEVEL_KEYS[gap])}: '{levels[gap]}' is not a valid "
                    f"{ctx.label(LEVEL_KEYS[gap])}.", col(LEVEL_KEYS[gap]))
            else:
                existing = ctx.location_of(levels)
                if existing is not None:
                    ev.levels, ev.location_id = levels, existing.pk
                else:
                    path = " / ".join(p for p in levels if p)
                    msg = f"location {path} is new."
                    deepest = next((k for k in reversed(LEVEL_KEYS) if levels[LEVEL_KEYS.index(k)] and k in keys), "")
                    add("new_location", msg, deepest)
                    r = rres.get(("new_location", msg))
                    if r is not None and r.resolution == "pick" and r.picked_id in ctx.location_by_id:
                        loc = ctx.location_by_id[r.picked_id]
                        ev.levels, ev.location_id = (loc.level1, loc.level2, loc.level3, loc.level4), loc.pk
                    elif r is not None and r.resolution == "accept":
                        ev.levels, ev.create_location = levels, True
                    else:
                        ev.levels = None
    elif asset is not None:
        ev.levels, ev.location_id = levels_now, asset.location_id

    # -- rate variant, parent, field values -----------------------------------------------------
    if "rate_variant" in changed:
        ev.rate_variant = changed["rate_variant"][1]
    if "parent_barcode" in changed:
        ev.parent_barcode = changed["parent_barcode"][1]
    elif not is_new and changed_row and "parent_barcode" in keys and not _text(cells, "parent_barcode") \
            and _text(issued, "parent_barcode"):
        ev.parent_barcode = ""
    if not is_new and "parent_barcode" in keys and changed_row and "parent_barcode" not in changed \
            and _text(issued, "parent_barcode") and not _text(cells, "parent_barcode"):
        ev.parent_barcode = ""
    if is_new and "parent_barcode" in changed:
        ev.parent_barcode = changed["parent_barcode"][1]

    def clean(key, text):
        return ctx.cleaner.clean(ac, {key: text}, asset.pk if asset else None)

    # the manufacturer field: name or alias, else a pick
    def mfr(text, key):
        known = ctx.cleaner.manufacturer(text)
        if known is not None:
            return known
        msg = f"manufacturer '{text}' is not in the list."
        add("unknown_manufacturer", msg, col(key))
        r = rres.get(("unknown_manufacturer", msg))
        if r is not None and r.resolution == "pick":
            picked = Manufacturer.objects.filter(pk=r.picked_id).first()
            if picked is not None:
                ev.alias = (text.strip(), picked.pk)
                return picked.name
        return None

    values = {}
    if ac is not None:
        for key in keys:
            fld = ctx.fields.get(key)
            if fld is None:
                continue
            text = _text(cells, key)
            if key in changed or (not is_new and False):
                pass
            if not text and key not in changed:
                continue
            if key in changed and not text:  # a cleared cell removes the value
                if not is_new:
                    ev.clear_values.append(key)
                    ev.changes.append({"key": key, "label": ctx.label(key), "old": changed[key][0], "new": ""})
                continue
            if not text:
                continue
            try:
                if key == ctx.mfr_key and fld.role == Field.Role.MANUFACTURER:
                    name = mfr(text, key)
                    if name is None:
                        continue
                    value = clean(key, name)[key]
                else:
                    value = clean(key, text).get(key)
            except ValidationError as e:
                if key in changed:
                    for msg in e.messages:
                        add("bad_value", _field_message(ctx, key, fld, text, msg), col(key))
                value = None
                if key not in changed and text:
                    values[key] = text  # unchanged cell: keep what was written as evidence
                continue
            if value is None:
                continue
            values[key] = value
            if key in changed:
                ev.set_values[key] = value
                if not is_new:
                    ev.changes.append({"key": key, "label": ctx.label(key), "old": changed[key][0], "new": str(value)})
        # the same unique value twice in one return
        for key, value in ev.set_values.items():
            if ctx.fields[key].unique:
                token = (key, str(value).lower())
                if token in seen_unique and seen_unique[token] != row.id:
                    other = next((d.row.row_number for d in done if d.row.id == seen_unique[token]), "?")
                    add("duplicate_value", f"{ctx.label(key)} {value} is also on row {other}.", col(key))
                else:
                    seen_unique[token] = row.id
    ev.evidence = {**values}
    for key, (old_v, new_v) in changed.items():
        if key in ("asset_class", "parent_barcode", "rate_variant") or key in LEVEL_KEYS:
            if not is_new:
                ev.changes.append({"key": key, "label": ctx.label(key), "old": old_v, "new": new_v})
    if ac is not None and ac.rate_variant_required and not (
            ev.rate_variant if ev.rate_variant is not None else (asset.rate_variant if asset else "")
            ) and (is_new or "rate_variant" in changed or not (asset and asset.rate_variant)):
        add("missing_required", f"{ctx.label('rate_variant')} is required.", col("rate_variant"))
    if ac is not None and ac.container and ctx.barcode_key and is_new and not (
            values.get(ctx.barcode_key) or ev.set_values.get(ctx.barcode_key)):
        add("missing_required", f"{ctx.label(ctx.barcode_key)} is required.", col(ctx.barcode_key))
    if ctx.barcode_key:
        ev.barcode = str(ev.set_values.get(ctx.barcode_key)
                         or ((asset.values or {}).get(ctx.barcode_key, "") if asset else ""))

    # -- entry columns: result, initials, date, defect ------------------------------------------
    raw_result = _text(cells, "result")
    result = ""
    if raw_result:
        result = RESULTS.get(raw_result.lower(), "")
        if not result or (is_new and result == REMOVED):
            add("bad_value", f"{ctx.label('result')}: '{raw_result}' is not a valid {ctx.label('result')}.",
                col("result"))
            result = ""
    elif is_new:
        result = NEW
    ev.result = result
    initials = _text(cells, "tech_initials")
    ev.initials = initials
    when = _text(cells, "date_serviced")
    ev.notes = _text(cells, "tech_notes")
    filled = bool(raw_result)
    required = ["tech_initials", "date_serviced"] if filled else []
    if result == FAIL:
        required += ["defect_description", "defect_severity"]
    for key, cdef in ctx.columns.items():
        if filled and cdef["required"] and key not in required and not _text(cells, key) and key in keys \
                and key not in ("subsystem",):
            if not (key in LEVEL_KEYS and key in changed):
                required.append(key)
    for key in required:
        if key in keys and not _text(cells, key):
            add("missing_required", f"{ctx.label(key)} is required.", col(key))
        elif key not in keys and key in ("tech_initials", "date_serviced"):
            add("missing_required", f"{ctx.label(key)} is required.")
    if when:
        ev.date_serviced = _parse_date(when)
        if ev.date_serviced is None:
            add("bad_value", f"{ctx.label('date_serviced')}: '{when}' is not a valid {ctx.label('date_serviced')}.",
                col("date_serviced"))
    severity = None
    sev_text = _text(cells, "defect_severity")
    if sev_text:
        severity = ctx.levels.get(sev_text.lower())
        if severity is None:
            add("bad_value", f"{ctx.label('defect_severity')}: '{sev_text}' is not a valid "
                f"{ctx.label('defect_severity')}.", col("defect_severity"))
    category = ""
    cat_text = _text(cells, "defect_category")
    if cat_text and ctx.categories:  # a contract without a list keeps no category
        category = ctx.categories.get(cat_text.lower(), "")
        if not category:
            add("bad_value", f"{ctx.label('defect_category')}: '{cat_text}' is not a valid "
                f"{ctx.label('defect_category')}.", col("defect_category"))
    if initials:
        parts = [p.strip() for p in initials.split("/") if p.strip()]
        known = [ctx.techs[p.lower()] for p in parts if p.lower() in ctx.techs]
        ev.technician_ids = [t.pk for t in known]
        if len(known) != len(parts) or not parts:
            add("unknown_initials", f"initials '{initials}' are not all technicians.", col("tech_initials"))
    defect_text = any(_text(cells, k) for k in (
        "defect_description", "defect_severity", "defect_category", "defect_material", "defect_labour",
        "defect_plant"))
    if result and result != FAIL and defect_text:
        msg = f"a defect is described but the result is {result}."
        add("defect_on_pass", msg, col("defect_description"))
        if resolution("defect_on_pass", msg) == "accept":
            for key in ("defect_description", "defect_severity"):
                if not _text(cells, key):
                    add("missing_required", f"{ctx.label(key)} is required.", col(key))
            _labour_or_inspection(ctx, cells, add, col)
    if result == FAIL:
        _labour_or_inspection(ctx, cells, add, col)
    raise_defect = result == FAIL or (
        result and any(e.kind == "defect_on_pass" and e.resolution == "accept" for e in rres.values()))
    if raise_defect and severity is not None and _text(cells, "defect_description"):
        ev.defect = {
            "description": _text(cells, "defect_description"), "severity_id": severity.pk,
            "category": category, "material": _text(cells, "defect_material"), "labour": _text(cells, "defect_labour"),
            "plant": _text(cells, "defect_plant"),
            "needs_inspection": _text(cells, "defect_needs_inspection").lower() == "yes",
        }
    if row.kind == ReturnRow.Kind.CHANGED_ONLY and (ev.changes or ev.set_values or ev.clear_values):
        add("no_result", "values were changed but no result was given.")

    # -- parent barcode ---------------------------------------------------------------------
    pb = ev.parent_barcode
    if pb:
        parent = _parent(ctx, pb)
        in_return = new_containers.get(pb.lower())
        if parent is None and in_return is None:
            add("parent_unresolved", f"parent barcode {pb} is not a container on this site.",
                col("parent_barcode"))
        elif ev.levels is not None:
            where = parent.location if parent is not None else next(
                (d.levels for d in done if d.row.id == in_return), None)
            plevels = (where.level1, where.level2, where.level3, where.level4) if parent is not None else where
            if plevels is not None and tuple(plevels) != tuple(ev.levels):
                add("child_elsewhere", "the asset is not at its parent's location.", col("parent_barcode"))

    # -- removal of a container with children ---------------------------------------------------
    if result == REMOVED and asset is not None:
        n = Asset.objects.filter(parent=asset, status=Asset.Status.ACTIVE).count()
        if n:
            add("container_has_children", f"{n} active assets are inside this container.")

    # -- work orders (Pass and Fail only) -------------------------------------------------------
    if result in (PASS, FAIL) and ev.class_id and ev.levels is not None and ev.date_serviced and ctx.freqs:
        _work_orders(ctx, ev, rres, add)
    return ev


def _labour_or_inspection(ctx, cells, add, col):
    """Stage 4 brief 1.2: a defect needs labour required, or Needs inspection = Yes."""
    if _text(cells, "defect_labour") or _text(cells, "defect_needs_inspection").lower() == "yes":
        return
    add("missing_required",
        f"{ctx.label('defect_labour')} is required, or set {ctx.label('defect_needs_inspection')} to Yes.",
        col("defect_labour"))


def _parent(ctx, barcode):
    if not ctx.barcode_key:
        return None
    if not hasattr(ctx, "containers"):  # one dict per return: lower-case barcode -> first container (lowest pk)
        ctx.containers = {}
        for a in Asset.objects.filter(site=ctx.site, status=Asset.Status.ACTIVE, asset_class__container=True
                                      ).select_related("location").order_by("pk"):
            code = (a.values or {}).get(ctx.barcode_key)
            if code is not None:
                ctx.containers.setdefault(str(code).lower(), a)
    return ctx.containers.get(barcode.lower())


def _work_orders(ctx, ev, rres, add):
    matches = {}
    if not hasattr(ctx, "matcher"):  # the contract's rules, loaded once per return
        ctx.matcher = rules_api.rule_matcher(ctx.site.pk, ctx.contract.pk)
    for fq in ctx.freqs:
        matches[fq.pk] = ctx.matcher.matching(
            ev.class_id, fq.pk, tuple(p for p in ev.levels if p) or ev.levels, ev.date_serviced)
    if not hasattr(ctx, "billable"):
        rules = rules_api.list_rules(ctx.contract.pk)
        ctx.billable = {r["id"]: r.get("billable", True) for r in rules}
        ctx.billing_mode = {r["id"]: r.get("billing_mode", "per_asset") for r in rules}
    billable = ctx.billable
    due = sorted(ctx.freqs, key=lambda x: -x.months)
    if ctx.supersede:
        top = next((fq for fq in due if matches[fq.pk]), None)
        targets = [top] if top else [due[0]]
    else:
        targets = list(reversed(due))
    accepted = []
    # 4a5-1f section 2: in a round of several frequencies (not supersede) a frequency with no rule is not due for
    # this asset; the exception stays when no frequency has a rule (once per row) and when two rules clash.
    skip_unmatched = not ctx.supersede and len(targets) > 1
    none_covered = not any(matches[fq.pk] for fq in targets)
    if skip_unmatched and none_covered:
        msg = "no work order rule covers this asset for " + " or ".join(fq.code for fq in targets) + "."
        add("no_work_order", msg)
        if (rres.get(("no_work_order", msg)) or _Blank).resolution == "accept":
            accepted = [fq.pk for fq in targets]
        targets = []
    for fq in targets:
        ids = matches[fq.pk]
        if len(ids) == 1:
            ev.work_orders.append((fq.pk, ids[0]))
            if not billable.get(ids[0], True):
                msg = f"the work order rule for {fq.code} is not billable."
                add("not_billable", msg)
        elif not ids and skip_unmatched:
            continue  # not due for this asset
        else:
            msg = f"no single work order rule covers {fq.code}."
            add("no_work_order", msg)
            if (rres.get(("no_work_order", msg)) or _Blank).resolution == "accept":
                accepted.append(fq.pk)
    ev.frequency_ids = sorted(
        {fq.pk for fq in ctx.freqs if matches[fq.pk]} | set(accepted),
        key=lambda pk: next(fq.months for fq in ctx.freqs if fq.pk == pk))
    _provider_findings(ctx, ev, add)


def _provider_findings(ctx, ev, add):
    """Stage 4 brief 3.1: ask each registered provider about the row's work orders (13.5 for the variant)."""
    checks = providers()
    if not checks or not ev.work_orders:
        return
    code = {fq.pk: fq.code for fq in ctx.freqs}
    variant = ev.rate_variant if ev.rate_variant is not None else (ev.asset.rate_variant if ev.asset else "")
    row = {
        "contract_id": ctx.contract.pk, "class_id": ev.class_id, "rate_variant": variant,
        "work_orders": [
            {"frequency_id": f, "frequency_code": code[f], "rule_id": rid,
             "billable": ctx.billable.get(rid, True), "billing_mode": ctx.billing_mode.get(rid, "per_asset")}
            for f, rid in ev.work_orders],
    }
    cache = ctx.__dict__.setdefault("provider_cache", {})  # same row facts, same findings: ask once per return
    key = (row["class_id"], variant, tuple((w["frequency_id"], w["rule_id"]) for w in row["work_orders"]))
    for check in checks:
        if (check, key) not in cache:
            cache[(check, key)] = list(check(row))
        for found in cache[(check, key)]:
            add(found["kind"], found["message"], found.get("column", ""))


class _Blank:
    resolution = ""


def for_return(ret):
    """(evaluations, context) for a staged return."""
    return evaluate(ret)
