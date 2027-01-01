"""Task list import (stage 4a5-2 brief 2): a client's job plan sheet becomes site task lists.

A source (subsystem, asset type) maps to zero or more SARA classes and each of those classes gets the SAME ordered
tasks (one to many is the normal case). Nothing is written until Apply."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from django.db import transaction

import sara.modules.class_library.api as library
from sara.core.models import AssetClass, ClassGroup, Frequency

from .models import TaskFrequencyMapping, TaskImportMapping

TARGETS = [
    ("subsystem", "Subsystem"),
    ("asset_type", "Asset type"),
    ("frequency", "Frequency (maintenance type)"),
    ("task_no", "Task number"),
    ("task_text", "Task text (required)"),
    ("active", "Active"),
]
GUESS = {
    "subsystem": ("subsystem", "sub-system", "sub system", "system"),
    "asset_type": ("asset type", "type"),
    "frequency": ("maintenance type", "frequency"),
    "task_no": ("taskno", "task no", "task number", "task no."),
    "task_text": ("task description", "task text", "task"),
    "active": ("active task", "active"),
}
NEEDS = "Map one column to Task text, Asset type and Frequency."
REQUIRED = ("task_text", "asset_type", "frequency")


def guess_columns(headings) -> dict:
    by_text = {}
    for h in headings:
        by_text.setdefault(h.strip().lower(), h)
    return {key: next((by_text[g] for g in names if g in by_text), "") for key, names in GUESS.items()}


def norm_space(text) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("\u2013", "-").replace("\u2014", "-")).strip().lower()


def norm_name(text) -> str:
    """A class or type name compared case-blind, single spaced, without a trailing `s` (`Expanders` = `Expander`)."""
    t = norm_space(text)
    return t[:-1] if t.endswith("s") and not t.endswith("ss") else t


def norm_subsystem(text) -> str:
    """Case, spaces, the word `System(s)` and a trailing `s` ignored: `Access Control Systems` = `Access Control`."""
    t = re.sub(r"\bsystems?\b", "", norm_space(text))
    return norm_name(re.sub(r"\s+", " ", t).strip())


def is_active(text) -> bool:
    return norm_space(text) not in ("no", "n", "false", "0", "inactive")


def guess_frequency(text, frequencies) -> int | None:
    t = norm_space(text)
    months = None
    m = re.match(r"^(\d+)\s*(monthly|months?|mths?)$", t)
    if m:
        months = int(m.group(1))
    elif t in ("annual", "annually", "yearly"):
        months = 12
    if months is None:
        return None
    return next((f.pk for f in frequencies if f.months == months), None)


def task_key(number):
    """Numeric task numbers first in number order, then text, then blank; ties keep file order."""
    n = (number or "").strip()
    if not n:
        return (2, 0, "")
    try:
        return (0, float(n), "")
    except ValueError:
        return (1, 0, n.lower())


@dataclass
class SourceRow:
    number: int
    subsystem: str
    asset_type: str
    frequency: str
    task_no: str
    text: str
    active: bool


@dataclass
class Parsed:
    rows: list = field(default_factory=list)
    pairs: list = field(default_factory=list)  # distinct (subsystem, type) in file order
    frequencies: list = field(default_factory=list)  # distinct frequency texts in file order


def parse(sheet, columns: dict) -> Parsed:
    def cell(r, key):
        head = columns.get(key)
        return (r.cells.get(head) or "").strip() if head else ""

    out = Parsed()
    seen_pairs, seen_freq = set(), set()
    for r in sheet.rows:
        if not any(r.cells.values()):
            continue
        row = SourceRow(r.number, cell(r, "subsystem"), cell(r, "asset_type"), cell(r, "frequency"),
                        cell(r, "task_no"), cell(r, "task_text"), is_active(cell(r, "active")) if columns.get("active") else True)
        out.rows.append(row)
        pair = (norm_space(row.subsystem), norm_space(row.asset_type))
        if row.asset_type and pair not in seen_pairs:
            seen_pairs.add(pair)
            out.pairs.append((row.subsystem, row.asset_type))
        f = norm_space(row.frequency)
        if f and f not in seen_freq:
            seen_freq.add(f)
            out.frequencies.append(row.frequency)
    return out


def _roots():
    groups = {g.pk: g for g in ClassGroup.objects.all()}
    out = {}
    for pk, g in groups.items():
        seen = {pk}
        while g.parent_id and g.parent_id in groups and g.parent_id not in seen:
            seen.add(g.parent_id)
            g = groups[g.parent_id]
        out[pk] = g
    return out


def class_options(subsystem) -> list[tuple[str, list]]:
    """[(subsystem name, [AssetClass])]: the classes under the subsystem the text names, else every class by subsystem."""
    roots = _roots()
    by_root: dict[int, list] = {}
    for c in AssetClass.objects.select_related("group").order_by("name"):
        by_root.setdefault(roots[c.group_id].pk, []).append(c)
    want = norm_subsystem(subsystem)
    named = [(roots_g.name, by_root.get(roots_g.pk, [])) for roots_g in sorted(set(roots.values()), key=lambda g: g.name)]
    hit = [(n, cl) for (n, cl), g in zip(named, sorted(set(roots.values()), key=lambda g: g.name))
           if want and norm_subsystem(g.name) == want and cl]
    return hit or [(n, cl) for n, cl in named if cl]


def preticked(asset_type, classes) -> set:
    """Class ids whose normalised name equals the asset type or starts with it, or each `/` part of it."""
    wanted = [norm_name(asset_type)] + ([norm_name(p) for p in asset_type.split("/")] if "/" in asset_type else [])
    wanted = [w for w in wanted if w]
    out = set()
    for c in classes:
        n = norm_name(c.name)
        if any(n == w or n.startswith(w) for w in wanted):
            out.add(c.pk)
    return out


def saved_classes(client_id, subsystem, asset_type) -> set | None:
    m = next((m for m in TaskImportMapping.objects.filter(client_id=client_id)
              if norm_space(m.source_subsystem) == norm_space(subsystem) and norm_space(m.source_type) == norm_space(asset_type)),
             None)
    return {c.pk for c in m.classes.all()} if m else None


def saved_frequency(client_id, text):
    """(found, frequency id or None)."""
    for m in TaskFrequencyMapping.objects.filter(client_id=client_id):
        if norm_space(m.source_text) == norm_space(text):
            return True, m.frequency_id
    return False, None


@dataclass
class Choices:
    classes: dict  # (norm subsystem, norm type) -> set of class ids
    frequencies: dict  # norm frequency text -> frequency id or None


@dataclass
class ListPlan:
    site_id: int
    site_name: str
    class_id: int
    class_label: str
    frequency_id: int
    frequency_code: str
    tasks: list
    status: str  # new | replaces | unchanged
    existing: int = 0

    @property
    def status_text(self) -> str:
        return {"new": "new", "unchanged": "unchanged"}.get(self.status, f"replaces {self.existing} tasks")


@dataclass
class Preview:
    plans: list = field(default_factory=list)
    inactive: int = 0
    left_out: list = field(default_factory=list)  # (row number, reason)
    duplicates: list = field(default_factory=list)  # (row number, type, frequency, task number)


def build_preview(parsed: Parsed, choices: Choices, sites) -> Preview:
    p = Preview()
    freq_codes = dict(Frequency.objects.values_list("pk", "code"))
    class_labels = {c.pk: f"{_roots()[c.group_id].name} / {c.name}" for c in AssetClass.objects.select_related("group")}
    blocks: dict = {}  # (class id, frequency id) -> {source type key: [(sort key, number, text)]} in first-seen order
    seen = set()
    for r in parsed.rows:
        if not r.active:
            p.inactive += 1
            continue
        if not r.text:
            p.left_out.append((r.number, "no task text"))
            continue
        class_ids = choices.classes.get((norm_space(r.subsystem), norm_space(r.asset_type)))
        if not class_ids:
            p.left_out.append((r.number, f"asset type '{r.asset_type}' is not mapped to a class"))
            continue
        freq_id = choices.frequencies.get(norm_space(r.frequency))
        if not freq_id:
            p.left_out.append((r.number, f"frequency '{r.frequency}' is not mapped"))
            continue
        dup = (norm_space(r.subsystem), norm_space(r.asset_type), freq_id, r.task_no.strip().lower())
        if r.task_no.strip() and dup in seen:
            p.duplicates.append((r.number, r.asset_type, r.frequency, r.task_no))
            continue
        seen.add(dup)
        src = (norm_space(r.subsystem), norm_space(r.asset_type))
        for cid in sorted(class_ids):
            blocks.setdefault((cid, freq_id), {}).setdefault(src, []).append((task_key(r.task_no), r.number, r.text))
    for site in sites:
        existing = {(d["asset_class_id"], d["frequency_id"]): d["tasks"]
                    for d in library.list_task_lists(sorted({k[0] for k in blocks}), site.pk) if d["source"] == "site"}
        for (cid, fid), by_src in sorted(blocks.items(), key=lambda kv: (class_labels[kv[0][0]], kv[0][1])):
            tasks = [text for rows in by_src.values() for _k, _n, text in sorted(rows, key=lambda x: (x[0], x[1]))]
            old = existing.get((cid, fid))
            status = "new" if old is None else "unchanged" if old == tasks else "replaces"
            p.plans.append(ListPlan(site.pk, f"{site.code} {site.name}", cid, class_labels[cid], fid, freq_codes[fid],
                                    tasks, status, len(old or [])))
    return p


def apply(preview: Preview, replace: bool) -> dict:
    counts = {"new": 0, "replaced": 0, "unchanged": 0, "kept": 0}
    with transaction.atomic():
        for pl in preview.plans:
            if pl.status == "unchanged":
                counts["unchanged"] += 1
            elif pl.status == "replaces" and not replace:
                counts["kept"] += 1
            else:
                library.set_task_list(pl.class_id, pl.frequency_id, pl.tasks, site_id=pl.site_id)
                counts["new" if pl.status == "new" else "replaced"] += 1
    return counts


def save_choices(client_id, parsed: Parsed, choices: Choices):
    """Remember the picks for this client: pre-filled next time."""
    for sub, typ in parsed.pairs:
        m, _ = TaskImportMapping.objects.get_or_create(client_id=client_id, source_subsystem=sub, source_type=typ)
        m.classes.set(choices.classes.get((norm_space(sub), norm_space(typ)), set()))
    for text in parsed.frequencies:
        TaskFrequencyMapping.objects.update_or_create(
            client_id=client_id, source_text=text,
            defaults={"frequency_id": choices.frequencies.get(norm_space(text))})
