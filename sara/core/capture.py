"""What an asset still needs captured on site (stage 4a9 Part A.1). Worked out, never stored.

An asset needs capture when (a) a detail its client class code row requires is blank, or (b) a field marked
`Capture on site when blank` that applies to its class is blank, or (c) its location has a blank level where the
site uses that level. Customer reports (`missing_details`) and the round workbook share rule (a) through here.
"""
from __future__ import annotations

from .models import ClassGroup, ClientClassCode, Field

# (word shown by customer reports, asset field role) of the details a client's class code can require
REQUIRED_ROLES = [("barcode", "barcode"), ("make", "manufacturer"), ("model", "model"), ("serial", "serial")]
# The kinds of "what is missing", for the screen's filter and per-detail counts
KIND_DETAIL, KIND_FIELD, KIND_LEVEL = "detail", "field", "level"


def required_of(code) -> set:
    flags = {"barcode": code.barcode_required, "make": code.make_required, "model": code.model_required,
             "serial": code.serial_required}
    return {word for word, on in flags.items() if on}


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def root_groups() -> dict[int, ClassGroup]:
    groups = {g.pk: g for g in ClassGroup.objects.all()}
    out = {}
    for pk, g in groups.items():
        seen = {pk}
        while g.parent_id and g.parent_id in groups and g.parent_id not in seen:
            seen.add(g.parent_id)
            g = groups[g.parent_id]
        out[pk] = g
    return out


class Rules:
    """The lookups for one or many clients, done once. `missing(asset)` needs asset.asset_class, .location, .site."""

    def __init__(self, client_id=None):
        self.fields = list(Field.objects.filter(active=True).order_by("order", "key"))
        self.role_key: dict[str, str] = {}
        self.role_label: dict[str, str] = {}
        for f in self.fields:
            if f.role and f.role not in self.role_key:
                self.role_key[f.role] = f.key
                self.role_label[f.role] = f.label
        self.roots = root_groups()
        self._codes: dict = {}
        self._client_id = client_id
        self._groups = {g.pk: g for g in ClassGroup.objects.all()}
        self._flagged = [f for f in self.fields if f.capture_on_site]
        self._applies: dict = {}  # (field pk, class pk) -> bool
        if client_id is not None:
            self._load(client_id)

    def _load(self, client_id):
        codes = list(ClientClassCode.objects.filter(client_id=client_id))
        self._codes[client_id] = (
            {c.asset_class_id: required_of(c) for c in codes if c.asset_class_id},
            {c.class_group_id: required_of(c) for c in codes if c.class_group_id})

    def _required(self, asset, root) -> set:
        client_id = self._client_id if self._client_id is not None else asset.site.client_id
        if client_id not in self._codes:
            self._load(client_id)
        by_class, by_group = self._codes[client_id]
        return by_class.get(asset.asset_class_id) or by_group.get(root.pk) or set()

    def role_text(self, asset, role) -> str:
        key = self.role_key.get(role)
        return _text((asset.values or {}).get(key)) if key else ""

    def required_words(self, asset) -> list[str]:
        """Rule (a): the details the asset's class code requires and the asset lacks (class's own row, else the
        subsystem's). Words are `barcode`, `make`, `model`, `serial`."""
        required = self._required(asset, self.roots[asset.asset_class.group_id])
        return [word for word, role in REQUIRED_ROLES if word in required and not self.role_text(asset, role)]

    def _field_applies(self, f, asset_class) -> bool:
        k = (f.pk, asset_class.pk)
        if k not in self._applies:
            self._applies[k] = f.applies_to(asset_class)
        return self._applies[k]

    def items(self, asset) -> list[tuple[str, str]]:
        """[(kind, label)] in order: required details, flagged fields, blank location levels. A label appears once."""
        out: list[tuple[str, str]] = []
        seen: set[str] = set()

        def add(kind, label):
            if label.lower() not in seen:
                seen.add(label.lower())
                out.append((kind, label))

        role_of = dict(REQUIRED_ROLES)
        for word in self.required_words(asset):
            add(KIND_DETAIL, self.role_label.get(role_of[word]) or word.capitalize())
        for f in self._flagged:
            if not _text((asset.values or {}).get(f.key)) and self._field_applies(f, asset.asset_class):
                add(KIND_FIELD, f.label)
        loc = asset.location
        for name, value in zip(asset.site.level_names(), (loc.level1, loc.level2, loc.level3, loc.level4)):
            if (name or "").strip() and not (value or "").strip():
                add(KIND_LEVEL, name.strip())
        return out

    def missing(self, asset) -> list[str]:
        """Labels of what is missing, e.g. ['Serial', 'Barcode']."""
        return [label for _, label in self.items(asset)]

    def missing_keys(self, asset) -> set[str]:
        """Field keys of the fields that are missing (for the workbook fill); levels have no field key."""
        keys = set()
        role_of = dict(REQUIRED_ROLES)
        for word in self.required_words(asset):
            k = self.role_key.get(role_of[word])
            if k:
                keys.add(k)
        for f in self._flagged:
            if not _text((asset.values or {}).get(f.key)) and self._field_applies(f, asset.asset_class):
                keys.add(f.key)
        loc = asset.location
        for i, (name, value) in enumerate(zip(asset.site.level_names(),
                                              (loc.level1, loc.level2, loc.level3, loc.level4)), start=1):
            if (name or "").strip() and not (value or "").strip():
                keys.add(f"level{i}")
        return keys


def to_capture_text(assets) -> dict[int, str]:
    """{asset id: 'Serial, Barcode'} for the assets that need capture (others are left out)."""
    assets = list(assets)
    rules = Rules()
    out = {}
    for a in assets:
        m = rules.missing(a)
        if m:
            out[a.pk] = ", ".join(m)
    return out
