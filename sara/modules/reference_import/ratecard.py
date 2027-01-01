"""Rate card import (stage 4c section 1): a customer's rate card sheet becomes the rate lines of one contract.

Rows are read, class and frequency texts resolved (by name or code, else once per client in the preview and remembered),
prices parsed, and the preview says which lines are new, changed (old -> new), unchanged or unreadable. Nothing is
written until Apply; Apply writes through pricing.api in one transaction. A missing rate is never an error here."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import sara.modules.pricing.api as pricing
from sara.core.models import AssetClass, ClientClassCode, Frequency

from .models import RateClassMapping, RateColumnMapping, RateFrequencyMapping
from .tasklists import guess_frequency, norm_name, norm_space

TARGETS = [
    ("asset_class", "Class (name or client class code, required)"),
    ("frequency", "Frequency (code or name; blank = remedial)"),
    ("kind", "Kind (service or remedial)"),
    ("variant", "Variant"),
    ("unit_price", "Unit price (required)"),
    ("description", "Description"),
    ("sor_code", "SOR code"),
]
GUESS = {
    "asset_class": ("class", "asset class", "asset type", "asset", "item", "equipment"),
    "frequency": ("frequency", "maintenance type", "freq"),
    "kind": ("kind", "type of rate", "rate type", "line type"),
    "variant": ("variant", "option"),
    "unit_price": ("unit price", "price", "rate", "unit rate", "cost", "amount"),
    "description": ("description", "details", "notes"),
    "sor_code": ("sor code", "sor", "sor no", "schedule of rates code", "item code"),
}
REQUIRED = ("asset_class", "unit_price")
NEEDS = "Map one column to Class and one to Unit price."
CENT = Decimal("0.01")


def guess_columns(headings, client_id=None) -> dict:
    """Saved mapping of the client where its headings are still in the file, else a guess from the heading text."""
    saved = {}
    if client_id:
        saved = {m.target: m.heading for m in RateColumnMapping.objects.filter(client_id=client_id)
                 if m.heading in headings}
    by_text = {}
    for h in headings:
        by_text.setdefault(h.strip().lower(), h)
    return {key: saved.get(key) or next((by_text[g] for g in names if g in by_text), "") for key, names in GUESS.items()}


def save_columns(client_id, columns: dict):
    for key, _label in TARGETS:
        RateColumnMapping.objects.update_or_create(client_id=client_id, target=key,
                                                   defaults={"heading": columns.get(key, "")})


def parse_price(text):
    """(Decimal rounded to cents, "") or (None, reason). `$`, commas and spaces are ignored; negatives are refused."""
    raw = (text or "").strip()
    if not raw:
        return None, "no price"
    cleaned = re.sub(r"[\s$,]", "", raw)
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        return None, f"price '{raw}' is not a number"
    if not value.is_finite() or value < 0:
        return None, f"price '{raw}' is not a usable number"
    return value.quantize(CENT, rounding=ROUND_HALF_UP), ""


@dataclass
class SourceRow:
    number: int
    class_text: str
    frequency_text: str
    kind_text: str
    variant: str
    price_text: str
    description: str
    sor_code: str


@dataclass
class Parsed:
    rows: list = field(default_factory=list)
    classes: list = field(default_factory=list)  # distinct class texts in file order
    frequencies: list = field(default_factory=list)  # distinct frequency texts in file order


def parse(sheet, columns: dict) -> Parsed:
    def cell(r, key):
        head = columns.get(key)
        return (r.cells.get(head) or "").strip() if head else ""

    out = Parsed()
    seen_c, seen_f = set(), set()
    for r in sheet.rows:
        if not any(r.cells.values()):
            continue
        row = SourceRow(r.number, cell(r, "asset_class"), cell(r, "frequency"), cell(r, "kind"), cell(r, "variant"),
                        cell(r, "unit_price"), cell(r, "description"), cell(r, "sor_code"))
        out.rows.append(row)
        c, f = norm_space(row.class_text), norm_space(row.frequency_text)
        if c and c not in seen_c:
            seen_c.add(c)
            out.classes.append(row.class_text)
        if f and f not in seen_f:
            seen_f.add(f)
            out.frequencies.append(row.frequency_text)
    return out


def class_index(client_id) -> dict:
    """norm text -> class id for every class name and every class code of the client; ambiguous texts map to None."""
    index: dict = {}

    def add(text, cid):
        key = norm_name(text)
        if not key:
            return
        if key in index and index[key] != cid:
            index[key] = None
        else:
            index.setdefault(key, cid)

    for c in AssetClass.objects.all():
        add(c.name, c.pk)
    for cc in ClientClassCode.objects.filter(client_id=client_id, asset_class__isnull=False):
        add(cc.code, cc.asset_class_id)
    return index


def guess_class(text, index) -> int | None:
    return index.get(norm_name(text))


def saved_class(client_id, text):
    """(found, class id or None)."""
    for m in RateClassMapping.objects.filter(client_id=client_id):
        if norm_space(m.source_text) == norm_space(text):
            return True, m.asset_class_id
    return False, None


def saved_frequency(client_id, text):
    for m in RateFrequencyMapping.objects.filter(client_id=client_id):
        if norm_space(m.source_text) == norm_space(text):
            return True, m.frequency_id
    return False, None


def guess_freq(text, frequencies) -> int | None:
    t = norm_space(text)
    for f in frequencies:
        if t in (norm_space(f.code), str(f.months) + "m"):
            return f.pk
    return guess_frequency(text, frequencies)


@dataclass
class Choices:
    classes: dict  # norm class text -> class id or None
    frequencies: dict  # norm frequency text -> frequency id or None


@dataclass
class Line:
    number: int
    kind: str
    class_id: int
    class_label: str
    frequency_id: int | None
    frequency_code: str
    variant: str
    unit_price: Decimal
    description: str
    sor_code: str
    status: str = "new"  # new | changed | unchanged
    old_price: Decimal | None = None

    @property
    def status_text(self) -> str:
        if self.status == "changed":
            if self.old_price != self.unit_price:
                return f"{self.old_price} -> {self.unit_price}"
            return "details changed"
        return self.status

    def as_api(self) -> dict:
        return {"kind": self.kind, "asset_class_id": self.class_id, "frequency_id": self.frequency_id,
                "variant": self.variant, "unit_price": self.unit_price, "description": self.description,
                "sor_code": self.sor_code}


@dataclass
class Preview:
    lines: list = field(default_factory=list)
    unreadable: list = field(default_factory=list)  # (row number, reason)
    remove_count: int = 0  # contract lines not in the file (only removed with Replace existing)

    def count(self, status):
        return sum(1 for ln in self.lines if ln.status == status)

    @property
    def count_new(self):
        return self.count("new")

    @property
    def count_changed(self):
        return self.count("changed")

    @property
    def count_unchanged(self):
        return self.count("unchanged")


def _kind(row, freq_id):
    """(kind, reason): an explicit kind wins; blank = service when a frequency text is given, else remedial."""
    t = norm_space(row.kind_text)
    if not t:
        return ("service" if row.frequency_text else "remedial"), ""
    if t in ("service", "s", "routine", "maintenance"):
        return "service", ""
    if t in ("remedial", "r", "repair"):
        return "remedial", ""
    return None, f"kind '{row.kind_text}' is not service or remedial"


def build_preview(parsed: Parsed, choices: Choices, contract_id: int) -> Preview:
    p = Preview()
    class_labels = {c.pk: f"{c.group.name} / {c.name}" for c in AssetClass.objects.select_related("group")}
    freq_codes = dict(Frequency.objects.values_list("pk", "code"))
    existing = {(d["kind"], d["asset_class_id"], d["frequency_id"], d["variant"]): d
                for d in pricing.list_rate_lines(contract_id)}
    seen: dict = {}
    for r in parsed.rows:
        if not r.class_text:
            p.unreadable.append((r.number, "no class"))
            continue
        cid = choices.classes.get(norm_space(r.class_text))
        if not cid:
            p.unreadable.append((r.number, f"class '{r.class_text}' is not mapped"))
            continue
        fid = None
        if r.frequency_text:
            fid = choices.frequencies.get(norm_space(r.frequency_text))
            if not fid:
                p.unreadable.append((r.number, f"frequency '{r.frequency_text}' is not mapped"))
                continue
        kind, why = _kind(r, fid)
        if kind is None:
            p.unreadable.append((r.number, why))
            continue
        if kind == "service" and not fid:
            p.unreadable.append((r.number, "a service line needs a frequency"))
            continue
        if kind == "remedial" and fid:
            p.unreadable.append((r.number, "a remedial line has no frequency"))
            continue
        price, why = parse_price(r.price_text)
        if price is None:
            p.unreadable.append((r.number, why))
            continue
        key = (kind, cid, fid, r.variant)
        if key in seen:
            p.unreadable.append((r.number, f"same line as row {seen[key]} (first kept)"))
            continue
        seen[key] = r.number
        line = Line(r.number, kind, cid, class_labels[cid], fid, freq_codes.get(fid, ""), r.variant, price,
                    r.description[:300], r.sor_code[:50])
        old = existing.get(key)
        if old is not None:
            line.old_price = old["unit_price"]
            same = (old["unit_price"] == price and (not line.description or old["description"] == line.description)
                    and (not line.sor_code or old["sor_code"] == line.sor_code))
            line.status = "unchanged" if same else "changed"
        p.lines.append(line)
    p.remove_count = sum(1 for k in existing if k not in seen)
    return p


def apply(preview: Preview, contract_id: int, replace: bool) -> dict:
    return pricing.apply_rate_lines(contract_id=contract_id, lines=[ln.as_api() for ln in preview.lines],
                                    replace=replace)


def save_choices(client_id, parsed: Parsed, choices: Choices):
    """Remember the picks for this client: pre-filled next time."""
    for text in parsed.classes:
        RateClassMapping.objects.update_or_create(
            client_id=client_id, source_text=text, defaults={"asset_class_id": choices.classes.get(norm_space(text))})
    for text in parsed.frequencies:
        RateFrequencyMapping.objects.update_or_create(
            client_id=client_id, source_text=text,
            defaults={"frequency_id": choices.frequencies.get(norm_space(text))})
