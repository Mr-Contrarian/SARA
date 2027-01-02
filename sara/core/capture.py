"""What an asset still needs captured on site (stage 4a9 Part A.1). Worked out, never stored.

An asset needs capture when (b) a field flagged `Capture on site when blank` that applies to its class is blank
(the flag's rule is `for every class it applies to`, or `only where the client class code requires it`: the class
code row's ticked details, matched to the field by its role), or (c) the site setting `Capture blank location
levels` is on and its location has a blank level where the site uses that level (4a12 Part A). No field is named in
code. The class code's required ticks alone no longer list an asset; `required_words` still gives the customer
reports' missing-details text (rule a, unchanged).
"""
from __future__ import annotations

from .models import CAPTURE_REQUIRED, ClassGroup, ClientClassCode, Field

# (word shown by customer reports, asset field role) of the details a client's class code can require
REQUIRED_ROLES = [("barcode", "barcode"), ("make", "manufacturer"), ("model", "model"), ("serial", "serial")]
# The kinds of "what is missing", for the screen's filter and per-detail counts
KIND_DETAIL, KIND_FIELD, KIND_LEVEL = "detail", "field", "level"
_WORD_OF_ROLE = {role: word for word, role in REQUIRED_ROLES}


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

        for f in self._flagged_blank(asset):
            add(KIND_FIELD, f.label)
        if asset.site.capture_blank_levels:
            loc = asset.location
            for name, value in zip(asset.site.level_names(), (loc.level1, loc.level2, loc.level3, loc.level4)):
                if (name or "").strip() and not (value or "").strip():
                    add(KIND_LEVEL, name.strip())
        return out

    def _flagged_blank(self, asset) -> list:
        """The flagged fields this asset lacks and is asked for, in field order."""
        required = None
        out = []
        for f in self._flagged:
            if _text((asset.values or {}).get(f.key)) or not self._field_applies(f, asset.asset_class):
                continue
            if f.capture_rule == CAPTURE_REQUIRED:
                if required is None:
                    required = self._required(asset, self.roots[asset.asset_class.group_id])
                if _WORD_OF_ROLE.get(f.role) not in required:
                    continue
            out.append(f)
        return out

    def missing(self, asset) -> list[str]:
        """Labels of what is missing, e.g. ['Serial', 'Barcode']."""
        return [label for _, label in self.items(asset)]

    def missing_keys(self, asset) -> set[str]:
        """Field keys of the fields that are missing (for the workbook fill); levels have no field key."""
        keys = {f.key for f in self._flagged_blank(asset)}
        if asset.site.capture_blank_levels:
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
