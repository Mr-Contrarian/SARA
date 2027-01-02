"""Resolving a staged import and building its preview (stage 4a4 brief 3, 9.4, 9.8, 9.9, 9.11, 9.12, 9.16, 9.17).

Nothing here writes to the register: `analyse` reads the sheet, the mapping, the site and the answers given so
far, and returns a `Plan` that the preview screen shows and the import step carries out.

Answers (stored on the run as JSON) are keyed by lower-cased text:

    {"classes": {"<subsystem>|<class>": {"action": "use", "class_id": 5}
                                      | {"action": "create", "name": "...", "group_id": 3}},
     "list_values": {"<field key>|<value>": {"action": "use", "value": "3"} | {"action": "add"}},
     "manufacturers": {"<name>": {"action": "use", "manufacturer_id": 2}},
     "subsystems": {"<name>": {"action": "use", "group_id": 1} | {"action": "create", "name": "..."}}}

A subsystem the answers create does not exist yet: the analysis stands a group with a negative id in for it, so
classes under it can be created in the same resolve pass; the import makes the subsystem first (4a5-2 brief 5.2).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from django.core.exceptions import ValidationError

from sara.core.fields import ValueCleaner
from sara.core.models import (
    AssetClass, AssetClassAlias, ClassGroup, ClassPairAlias, ClientClassCode, Field, Location, Manufacturer,
    ManufacturerAlias,
)

from .models import LEVELS, ImportAlias
from .reader import SheetData

FORMULA_WARNING = "{n} formula cells have no saved value; open the file in Excel, save it, and upload it again."
LEVEL_MAX = 100
ITEM_MAX = 200


def class_key(subsystem: str, name: str) -> str:
    return f"{(subsystem or '').strip().lower()}|{(name or '').strip().lower()}"


def item_key(field_key: str, value: str) -> str:
    return f"{field_key}|{(value or '').strip().lower()}"


@dataclass
class RowError:
    row: int
    heading: str
    message: str


@dataclass
class PlannedRow:
    number: int
    levels: tuple = ("", "", "", "")
    class_id: int | None = None  # an existing class
    new_class: tuple | None = None  # (group_id, lower name) of a class the import creates
    class_name: str = ""
    subsystem_name: str = ""
    root_id: int | None = None
    values: dict = field(default_factory=dict)  # field key -> value, ready for create_asset
    rate_variant: str = ""
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    why: str = ""
    cls: object = field(default=None, repr=False)  # the AssetClass (a temporary one for a class the import creates)
    barcode_old: str = ""  # substitute mode: the barcode as it was in the file (trimmed)
    barcode_new: str = ""  # substitute mode: the barcode the asset gets
    substitute: str = ""  # substitute mode: the value of the substitute column on this row
    held: list = field(default_factory=list)  # open answers (4a11): dicts kind, key, label; the row is held back
    raw: dict = field(default_factory=dict)  # field role -> the text in the file (display columns of held rows)


@dataclass
class Plan:
    rows_read: int = 0
    blank_skipped: int = 0
    rows: list = field(default_factory=list)  # every PlannedRow, in file order
    warnings: list = field(default_factory=list)  # strings
    pending_classes: list = field(default_factory=list)  # dicts: key, subsystem, name, rows, group_ids
    pending_items: list = field(default_factory=list)  # dicts: key, field_key, field_label, list_name, value, rows
    pending_subsystems: list = field(default_factory=list)  # dicts: key, name, rows
    new_subsystems: list = field(default_factory=list)  # dicts: group_id (negative until imported), name, rows
    answer_errors: list = field(default_factory=list)
    new_classes: list = field(default_factory=list)  # dicts: group_id, name, rows
    new_items: list = field(default_factory=list)  # dicts: field_key, value, rows
    new_manufacturers: list = field(default_factory=list)  # dicts: name, rows, key
    new_codes: list = field(default_factory=list)  # dicts: kind, target_id, target_key, name, code
    new_locations: list = field(default_factory=list)  # level tuples
    assets_by_class: list = field(default_factory=list)  # (subsystem, class, count)
    errors: list = field(default_factory=list)  # RowError, every row
    kept: list = field(default_factory=list)  # PlannedRow that will be imported
    skip_errors: bool = False
    barcode_changes: list = field(default_factory=list)  # (row number, old, new) of rows that will be imported

    @property
    def barcode_change_lines(self) -> list:
        """Brief 12.6: the first 20 changes as `row <n>: <old or blank> -> <new or blank>`."""
        return [f"row {n}: {old or 'blank'} -> {new or 'blank'}" for n, old, new in self.barcode_changes[:20]]

    @property
    def unresolved(self) -> bool:
        return bool(self.pending_classes or self.pending_items or self.pending_subsystems or self.answer_errors)

    @property
    def importable(self) -> list:
        """Rows that become assets now: no row error and no open answer (4a11)."""
        return [r for r in self.kept if not r.held]

    @property
    def held_rows(self) -> list:
        """Rows with an open answer and no row error: stored on the run and assigned later (4a11 A1)."""
        return [r for r in self.kept if r.held]

    @property
    def held_reasons(self) -> list:
        """(label, rows) for each open answer that holds rows back."""
        counts = {}
        for r in self.held_rows:
            for h in r.held:
                slot = counts.setdefault((h["kind"], h["key"]), [h["label"], 0])
                slot[1] += 1
        return [tuple(v) for v in counts.values()]

    @property
    def error_rows(self) -> list:
        return [r for r in self.rows if r.errors]

    @property
    def nothing_to_import(self) -> bool:
        return not self.kept

    @property
    def can_import(self) -> bool:
        # open answers no longer block: their rows are held (4a11); an answer that cannot be carried out still does
        if self.answer_errors or not self.kept:
            return False
        return self.skip_errors or not self.error_rows


def groups_under(root: ClassGroup | None) -> list[ClassGroup]:
    """The groups a created class may go in: the subsystem's own tree, else every group."""
    groups = list(ClassGroup.objects.all())
    if root is not None and root.pk < 0:  # a subsystem the import will create: it has no groups under it yet
        return [root]
    if root is None:
        return sorted(groups, key=lambda g: g.path())
    ids = {root.pk} | root.descendant_ids()
    return sorted((g for g in groups if g.pk in ids), key=lambda g: g.path())


class _World:
    """Lookup tables read once per analysis."""

    def __init__(self, mapping, site):
        self.mapping, self.site = mapping, site
        self.client_id = site.client_id
        self.cleaner = ValueCleaner(client_id=self.client_id, bulk=True, site_id=site.pk)
        self.groups = {g.pk: g for g in ClassGroup.objects.all()}
        self.root_of = {}
        for gid in self.groups:
            g = gid
            while self.groups[g].parent_id:
                g = self.groups[g].parent_id
            self.root_of[gid] = g
        self.roots = {self.groups[r].name.strip().lower(): self.groups[r] for r in set(self.root_of.values())}
        self.classes = list(AssetClass.objects.select_related("group"))
        self.class_by_id = {c.pk: c for c in self.classes}
        self.class_aliases = {a.alias.strip().lower(): a.asset_class_id for a in AssetClassAlias.objects.all()}
        self.pair_aliases = {(a.subsystem_text.strip().lower(), a.class_text.strip().lower()): a.asset_class_id
                             for a in ClassPairAlias.objects.all()}
        self.list_aliases = {
            (a.field_key, a.source_text.strip().lower()): a.target
            for a in ImportAlias.objects.filter(mapping=mapping, kind=ImportAlias.Kind.LIST_VALUE)
        } if mapping.pk else {}
        self.make_ids = {m.pk: m for m in Manufacturer.objects.all()}
        self.locations = set(
            Location.objects.filter(site=site).values_list("level1", "level2", "level3", "level4"))
        self.group_codes, self.class_codes = {}, {}
        for c in ClientClassCode.objects.filter(client_id=self.client_id):
            if c.asset_class_id:
                self.class_codes[c.asset_class_id] = c.code
            else:
                self.group_codes[c.class_group_id] = c.code
        self.fields = self.cleaner.by_key
        self._retired = {}  # list field pk -> lower-cased retired items, read once
        self.blank = mapping.repeated_barcodes == "blank"  # 4a12 B1: keeper keeps it, the rest stay blank, no error
        self.substitute = mapping.repeated_barcodes in ("substitute", "blank")  # both settle barcodes for the whole file
        self.required_groups = {c.class_group_id for c in ClientClassCode.objects.filter(
            client_id=self.client_id, barcode_required=True, class_group__isnull=False)}
        self.required_classes = {c.asset_class_id for c in ClientClassCode.objects.filter(
            client_id=self.client_id, barcode_required=True, asset_class__isnull=False)}
        self._required = {}
        self.virtual = {}  # lower-cased name -> the stand-in group of a subsystem the answers create
        self.pending_subsystems = {}

    def stand_in_subsystem(self, name):
        """The group (negative id) standing in for a subsystem the import will create; one per name."""
        key = name.strip().lower()
        if key not in self.virtual:
            group = ClassGroup(name=name.strip(), parent=None)
            group.pk = -(len(self.virtual) + 1)
            self.virtual[key] = group
            self.groups[group.pk] = group
            self.root_of[group.pk] = group.pk
            self.roots[key] = group
        return self.virtual[key]

    def barcode_required(self, cls) -> bool:
        """The client says assets of `cls` must carry a barcode: its own code row, or a row on its group or a
        group above it (brief 12.1; a class the import creates has no row yet)."""
        if cls is None or cls.pk is None or cls.pk < 0:
            return False
        if cls.pk not in self._required:
            chain, gid = set(), cls.group_id
            while gid is not None and gid not in chain:
                chain.add(gid)
                gid = self.groups[gid].parent_id
            self._required[cls.pk] = cls.pk in self.required_classes or bool(chain & self.required_groups)
        return self._required[cls.pk]

    def barcode_field(self):
        return next((f for f in self.fields.values() if f.role == Field.Role.BARCODE), None)

    def classes_named(self, name, root_id=None):
        wanted = name.strip().lower()
        out = [c for c in self.classes if c.name.strip().lower() == wanted]
        if root_id is not None:
            out = [c for c in out if self.root_of[c.group_id] == root_id]
        return out

    def retired_item(self, fld, value):
        wanted = value.strip().lower()
        live = {v.lower() for v in self.cleaner.items(fld)}
        if wanted in live:
            return False
        if fld.pk not in self._retired:
            self._retired[fld.pk] = {
                v.strip().lower() for v in fld.value_list.items.filter(retired_at__isnull=False).values_list(
                    "value", flat=True)}
        return wanted in self._retired[fld.pk]


def analyse(sheet: SheetData, mapping, site, answers: dict | None = None, skip_errors: bool = False,
            earlier_held: dict | None = None) -> Plan:
    """Read every row of `sheet` through `mapping` for `site`; `answers` are the resolve-step answers so far."""
    answers = answers or {}
    world = _World(mapping, site)
    world.held_before = earlier_held or {}
    plan = Plan(skip_errors=skip_errors)
    targets = {}  # target -> heading (single targets)
    field_headings = {}  # key -> heading
    for column in mapping.mapped_columns():
        if column.heading not in sheet.headings:
            continue
        if column.target.startswith("field:"):
            field_headings[column.target[6:]] = column.heading
        else:
            targets[column.target] = column.heading
    mapped_headings = list(targets.values()) + list(field_headings.values())

    pending_classes, pending_items = {}, {}
    new_classes, new_items, new_makes, new_codes = {}, {}, {}, {}
    code_seen = {}  # ("group"|"class", id or key) -> (code, row)
    unique_seen = {}  # (field key, lower value) -> row number
    unsaved_cells = 0

    for row in sheet.rows:
        present = [h for h in mapped_headings if row.cells.get(h) is not None]
        unsaved = [h for h in mapped_headings if h in row.unsaved]
        unsaved_cells += len(unsaved)
        if not present and not unsaved:
            plan.blank_skipped += 1
            continue
        plan.rows_read += 1
        planned = PlannedRow(number=row.number)
        plan.rows.append(planned)
        _row(world, plan, planned, row, targets, field_headings, answers, pending_classes, pending_items,
             new_classes, new_items, new_makes, new_codes, code_seen, unique_seen)
    if unsaved_cells:
        plan.warnings.append(FORMULA_WARNING.format(n=unsaved_cells))

    if world.substitute:
        _substitute_barcodes(world, plan, field_headings)
    for planned in plan.rows:
        plan.errors.extend(planned.errors)
    plan.kept = [r for r in plan.rows if not r.errors]
    if world.substitute:
        plan.barcode_changes = [(r.number, r.barcode_old, r.barcode_new) for r in plan.importable
                                if r.barcode_old != r.barcode_new]
    plan.pending_subsystems = list(world.pending_subsystems.values())
    _aggregate(world, plan, pending_classes, pending_items, new_classes, new_items, new_makes, new_codes, answers)
    return plan


def _unknown_subsystem(world, sub_text, answers):
    """The group an answer gives an unknown subsystem text: an existing subsystem, or a stand-in for a new one."""
    answer = (answers.get("subsystems") or {}).get(sub_text.strip().lower())
    if not answer:
        return None
    if answer.get("action") == "use":
        group = world.groups.get(answer.get("group_id"))
        return group if group is not None and group.parent_id is None and group.pk > 0 else None
    if answer.get("action") == "create" and (answer.get("name") or "").strip():
        return world.stand_in_subsystem(answer["name"])
    return None


def _held_class(sub_text, class_text, key):
    where = f" under '{sub_text.strip()}'" if sub_text and sub_text.strip() else ""
    return {"kind": "class", "key": key, "label": f"Class '{class_text.strip()}'{where} is not known"}


def _group_ids_for(world, subsystem_text):
    root = world.roots.get((subsystem_text or "").strip().lower())
    return [g.pk for g in groups_under(root)]


def squash(text):
    """Trim and collapse repeated spaces, for matching makes and classes."""
    return " ".join(text.split())


def _row(world, plan, p, row, targets, field_headings, answers, pending_classes, pending_items,
         new_classes, new_items, new_makes, new_codes, code_seen, unique_seen):
    cells = row.cells

    def get(target):
        heading = targets.get(target)
        value = cells.get(heading) if heading else None
        if target in ("class", "subsystem") and isinstance(value, str):
            value = squash(value)  # 'Ethernet  Directr ' matches 'Ethernet Directr' (4a11 C3)
        return value

    def err(heading, message):
        p.errors.append(RowError(p.number, heading, message))

    if world.substitute:
        p.substitute = (cells.get(world.mapping.substitute_column) or "").strip()

    # --- levels (3.1)
    raw = [get(level) for level in LEVELS]
    if raw[0] is None:
        err(targets.get("level1", "Level 1"), "Level 1 is blank.")
    last = max((i for i, v in enumerate(raw) if v is not None), default=-1)
    gap = world.mapping.gap_text
    levels = tuple((v if v is not None else (gap if i < last else "")) for i, v in enumerate(raw))
    for i, v in enumerate(levels):
        if len(v) > LEVEL_MAX:
            err(targets.get(LEVELS[i], f"Level {i + 1}"), f"Level {i + 1} is longer than {LEVEL_MAX} characters.")
    p.levels = levels

    # --- class (3.2)
    cls, class_heading = None, targets.get("class", "Class")
    class_text, sub_text = get("class"), get("subsystem")
    root = None
    waiting = False  # the subsystem text is not known yet and waits for an answer
    if sub_text is not None:
        root = world.roots.get(sub_text.strip().lower())
        pair = (sub_text.strip().lower(), (class_text or "").strip().lower())
        if root is None and class_text is not None and pair not in world.pair_aliases \
                and class_text.strip().lower() not in world.class_aliases:
            root = _unknown_subsystem(world, sub_text, answers)
            if root is None:
                entry = world.pending_subsystems.setdefault(
                    sub_text.strip().lower(), {"key": sub_text.strip().lower(), "name": sub_text.strip(), "rows": 0})
                entry["rows"] += 1
                waiting = True
                p.held.append({"kind": "subsystem", "key": sub_text.strip().lower(),
                               "label": f"Subsystem '{sub_text.strip()}' is not known"})
    if class_text is None:
        err(class_heading, "Class is blank.")
    else:
        p.class_name = class_text
        aliased = world.pair_aliases.get(((sub_text or "").strip().lower(), class_text.strip().lower())) \
            or world.class_aliases.get(class_text.strip().lower())
        if aliased is not None:
            cls = world.class_by_id[aliased]
        elif waiting:
            pass
        elif sub_text is not None and root is None:
            err(targets.get("subsystem", "Subsystem"), f"'{sub_text}' is not a subsystem.")
        else:
            matches = world.classes_named(class_text, root.pk if root else None)
            if len(matches) == 1:
                cls = matches[0]
            elif len(matches) > 1:
                if root is not None:
                    err(class_heading,
                        f"Class '{class_text}' is in more than one group of {root.name}; use an alias.")
                elif len({world.root_of[c.group_id] for c in matches}) > 1:
                    err(class_heading,
                        f"Class '{class_text}' is in more than one subsystem; map a Subsystem column.")
                else:
                    err(class_heading, f"Class '{class_text}' is in more than one group of "
                                       f"{world.groups[world.root_of[matches[0].group_id]].name}; use an alias.")
            else:
                key = class_key(sub_text or "", class_text)
                answer = answers.get("classes", {}).get(key)
                if answer and answer.get("action") == "use" and answer.get("class_id") in world.class_by_id:
                    cls = world.class_by_id[answer["class_id"]]
                elif answer and answer.get("action") == "create" and (answer.get("name") or "").strip():
                    gid = answer.get("group_id")
                    if gid in world.groups and (root is None or world.root_of[gid] == root.pk):
                        name = answer["name"].strip()
                        cls = AssetClass(group=world.groups[gid], group_id=gid, name=name)
                        cls.pk = -(len(new_classes) + 1) if (gid, name.lower()) not in new_classes else \
                            new_classes[(gid, name.lower())]["temp_pk"]
                        entry = new_classes.setdefault(
                            (gid, name.lower()), {"group_id": gid, "name": name, "rows": 0, "temp_pk": cls.pk,
                                                   "key": key})
                        entry["rows"] += 1
                        p.new_class = (gid, name.lower())
                    else:
                        _pending_class(pending_classes, key, sub_text, class_text, world, root)
                        pending_classes[key]["rows"] += 1
                        p.held.append(_held_class(sub_text, class_text, key))
                else:
                    entry = _pending_class(pending_classes, key, sub_text, class_text, world, root)
                    entry["rows"] += 1
                    p.held.append(_held_class(sub_text, class_text, key))
    p.cls = cls
    if cls is not None:
        p.class_name = cls.name
        p.root_id = world.root_of[cls.group_id]
        p.subsystem_name = world.groups[p.root_id].name
        if cls.pk > 0:
            p.class_id = cls.pk
    elif p.class_name:
        p.subsystem_name = root.name if root else (sub_text or "")
        p.root_id = root.pk if root else None

    # --- rate variant (9.2)
    variant = get("rate_variant")
    p.rate_variant = variant or ""
    if cls is not None and cls.rate_variant_required and not p.rate_variant:
        err(targets.get("rate_variant", "Rate variant"), f"Rate variant is required for {cls.name}.")

    # --- client codes (3.3)
    if cls is not None:
        for kind, target, name, owner in (
            ("group", "client_group_code", p.subsystem_name, p.root_id),
            ("class", "client_class_code", cls.name, cls.pk if cls.pk > 0 else p.new_class),
        ):
            code = get(target)
            if code is None:
                continue
            existing = (world.group_codes.get(owner) if kind == "group" else
                        world.class_codes.get(owner) if cls.pk > 0 else None)
            seen = code_seen.get((kind, owner))
            if seen is not None and seen[0] != code:
                err(targets[target], f"Code '{code}' differs from the client's code '{seen[0]}' for {name}.")
            elif existing is not None and existing != code:
                err(targets[target], f"Code '{code}' differs from the client's code '{existing}' for {name}.")
            elif existing is None and seen is None:
                code_seen[(kind, owner)] = (code, p.number)
                new_codes[(kind, owner)] = {"kind": kind, "owner": owner, "name": name, "code": code}

    # --- field values (3.4, 3.5)
    values = {}
    for key, heading in field_headings.items():
        value = cells.get(heading)
        if value is None:
            continue
        fld = world.fields.get(key)
        if fld is None:
            err(heading, f"Field '{key}' is not active.")
            continue
        if fld.role:
            p.raw[fld.role] = str(value).strip()
        if world.substitute and fld.role == Field.Role.BARCODE:
            p.barcode_old = str(value).strip()  # settled for the whole file in _substitute_barcodes (brief 12.3)
        if cls is None:
            continue
        if not world.cleaner.applies(fld, cls):
            p.warnings.append(f"{heading}: {fld.label} does not apply to {cls.name}; value dropped.")
            continue
        if world.substitute and fld.role == Field.Role.BARCODE:
            continue
        resolved = _field_value(world, plan, p, fld, heading, value, answers, pending_items, new_items, new_makes)
        if resolved is None:
            continue
        if fld.unique or fld.role == Field.Role.SITE_REF:
            ukey = (key, resolved.lower())
            if ukey in unique_seen:
                label = ("Barcode" if fld.role == Field.Role.BARCODE else
                         "Site asset ref" if fld.role == Field.Role.SITE_REF else fld.label)
                err(heading, f"{label} {resolved} is already on row {unique_seen[ukey]}.")
                continue
            unique_seen[ukey] = p.number
        values[key] = resolved
    p.values = values
    for role in ("barcode", "site_ref"):  # a re-upload must not duplicate a row an earlier run still holds (4a11 A4)
        seen = world.held_before.get((role, p.raw.get(role, "").lower())) if p.raw.get(role) else None
        if seen:
            err(next((h for k, h in field_headings.items() if getattr(world.fields.get(k), "role", "") == role), role),
                f"Already held from run #{seen[0]} row {seen[1]} "
                                              f"({role.replace('_', ' ')} {p.raw[role]}); assign or discard it there.")
    if not world.substitute and cls is not None and cls.container and not str(_barcode(world, values)).strip():
        err(targets_barcode_heading(world, field_headings), "A container needs a barcode.")


def _substitute_barcodes(world, plan, field_headings):
    """Brief 12.3 to 12.5: settle every row's barcode when the mapping substitutes repeated barcodes.

    Rows with an error already do not take part. The keeper of a group sharing one barcode is the first row whose
    class needs a barcode, else the first row; the others take their substitute value (class needs a barcode)
    or none. A row with no barcode whose class needs one takes its substitute value."""
    fld = world.barcode_field()
    if fld is None:
        return
    heading = targets_barcode_heading(world, field_headings)
    sub_heading = world.mapping.substitute_column
    rows = [r for r in plan.rows if not r.errors and not r.held and r.cls is not None
            and world.cleaner.applies(fld, r.cls)]
    groups = {}
    for r in rows:
        if r.barcode_old:
            groups.setdefault(r.barcode_old.lower(), []).append(r)
    keeper = {}
    for key, members in groups.items():
        keeper[key] = next((m for m in members if world.barcode_required(m.cls)), members[0])
    for r in rows:
        required = world.barcode_required(r.cls)
        if r.barcode_old and keeper[r.barcode_old.lower()] is r:
            new = r.barcode_old
        elif required and not world.blank:
            new = r.substitute
            if not new:
                r.errors.append(RowError(r.number, sub_heading, f"Row {r.number} needs a barcode but "
                                                               f"{sub_heading} is blank."))
                continue
        else:
            new = ""
        r.barcode_new = new
    seen = {}  # lower barcode -> row number, in file order
    for r in rows:
        if r.errors:
            continue
        new = r.barcode_new
        if not new:
            if r.cls.container:
                r.errors.append(RowError(r.number, heading, "A container needs a barcode."))
            continue
        cleaned = _clean_one(world, r, fld, heading, new)
        if cleaned is None:
            continue
        if cleaned.lower() in seen:
            r.errors.append(RowError(r.number, heading, f"Barcode {cleaned} is already on row {seen[cleaned.lower()]}."))
            continue
        seen[cleaned.lower()] = r.number
        r.values[fld.key] = cleaned
        r.barcode_new = cleaned


def targets_barcode_heading(world, field_headings):
    for key, heading in field_headings.items():
        fld = world.fields.get(key)
        if fld is not None and fld.role == Field.Role.BARCODE:
            return heading
    return "Barcode"


def _barcode(world, values):
    for key, fld in world.fields.items():
        if fld.role == Field.Role.BARCODE:
            return values.get(key, "")
    return ""


def _pending_class(pending, key, sub_text, class_text, world, root):
    if key not in pending:
        pending[key] = {
            "key": key, "subsystem": sub_text or "", "name": class_text, "rows": 0,
            "root_id": root.pk if root else None,
            "group_ids": _group_ids_for(world, sub_text),
        }
    return pending[key]


def _field_value(world, plan, p, fld, heading, value, answers, pending_items, new_items, new_makes):
    """The value to store, or None when the row has an error or the value waits for an answer."""
    def err(message):
        p.errors.append(RowError(p.number, heading, message))

    if fld.type == Field.Type.LIST and fld.role == Field.Role.MANUFACTURER:
        value = squash(value)
        canonical = world.cleaner.manufacturer(value)
        if canonical is not None:
            return canonical
        key = value.lower()
        answer = answers.get("manufacturers", {}).get(key)
        if answer and answer.get("action") == "use" and answer.get("manufacturer_id") in world.make_ids:
            return world.make_ids[answer["manufacturer_id"]].name
        if answer and answer.get("action") == "alias_of_new":  # 'Senstrar' is an alias of the new name 'Senstar'
            target = answer.get("target_key", "")
            other = answers.get("manufacturers", {}).get(target)
            if target != key and not (other and other.get("action") == "alias_of_new"):
                entry = new_makes.setdefault(target, {"key": target, "name": answer.get("target_name") or target,
                                                      "rows": 0})
                entry["rows"] += 1
                entry.setdefault("aliases", [])
                if value not in entry["aliases"]:
                    entry["aliases"].append(value)
                return entry["name"]
        entry = new_makes.setdefault(key, {"key": key, "name": value, "rows": 0})
        entry["rows"] += 1
        return value
    if fld.type == Field.Type.LIST:
        live = {i.lower(): i for i in world.cleaner.items(fld)}
        found = live.get(value.lower())
        if found is not None:
            return found
        target = world.list_aliases.get((fld.key, value.lower()))
        if target is not None and target in live.values():
            return target
        if world.retired_item(fld, value):
            err(f"'{value}' is a retired item of {fld.value_list.name}; restore it in setup.")
            return None
        key = item_key(fld.key, value)
        answer = answers.get("list_values", {}).get(key)
        if answer and answer.get("action") == "use" and answer.get("value") in live.values():
            return answer["value"]
        if answer and answer.get("action") == "add":
            if len(value) > ITEM_MAX:
                err(f"'{value}' is longer than {ITEM_MAX} characters.")
                return None
            entry = new_items.setdefault((fld.key, value.lower()), {"field_key": fld.key, "value": value, "rows": 0})
            entry["rows"] += 1
            return entry["value"]
        entry = pending_items.setdefault(key, {
            "key": key, "field_key": fld.key, "field_label": fld.label, "list_name": fld.value_list.name,
            "value": value, "rows": 0,
        })
        entry["rows"] += 1
        p.held.append({"kind": "list_value", "key": key,
                       "label": f"{fld.label} '{value.strip()}' is not in the list {fld.value_list.name}"})
        return None
    return _clean_one(world, p, fld, heading, value)


def _clean_one(world, p, fld, heading, value):
    try:
        cleaned = world.cleaner.clean(p.cls, {fld.key: value})
    except ValidationError as exc:
        for message in exc.messages:
            p.errors.append(RowError(p.number, heading, message))
        return None
    return cleaned.get(fld.key)


def _aggregate(world, plan, pending_classes, pending_items, new_classes, new_items, new_makes, new_codes, answers):
    plan.pending_classes = list(pending_classes.values())
    plan.pending_items = list(pending_items.values())
    kept_rows = plan.importable
    # answers that cannot be carried out
    for entry in new_classes.values():
        group = world.groups[entry["group_id"]]
        taken = any(c.group_id == group.pk and c.name.strip().lower() == entry["name"].lower()
                    for c in world.classes)
        if taken:
            plan.answer_errors.append(f"A class named '{entry['name']}' already exists in {group.path()}.")
    plan.new_classes = [
        {"group_id": e["group_id"], "name": e["name"], "rows": e["rows"]} for e in new_classes.values()
    ]
    plan.new_items = list(new_items.values())
    used = {}
    for r in kept_rows:
        if r.root_id is not None and r.root_id < 0:
            used[r.root_id] = used.get(r.root_id, 0) + 1
    plan.new_subsystems = [{"group_id": g.pk, "name": g.name, "rows": used.get(g.pk, 0)}
                           for g in world.virtual.values()]
    plan.new_manufacturers = list(new_makes.values())
    plan.new_codes = list(new_codes.values())
    # locations
    seen, fresh = set(), []
    for r in kept_rows:
        if r.levels[0] and r.levels not in world.locations and r.levels not in seen:
            seen.add(r.levels)
            fresh.append(r.levels)
    plan.new_locations = fresh
    counts = {}
    for r in kept_rows:
        key = (r.subsystem_name, r.class_name)
        counts[key] = counts.get(key, 0) + 1
    plan.assets_by_class = sorted((s, c, n) for (s, c), n in counts.items())
