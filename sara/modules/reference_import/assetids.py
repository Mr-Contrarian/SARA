"""Client asset ID import (stage 4c-2 section 2): the IDs the customer's FM company returns against our register.

Rows are matched to assets by barcode first (unique per client), then by the site asset ref (unique per site). The
preview sorts every row into one bucket; nothing is written until Apply, which writes only the `client_asset_id` value
of each chosen asset, in one transaction, through the asset's own save so the usual audit records it."""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from sara.core.fields import ValueCleaner, field_for_role
from sara.core.models import Asset, Field, Site

from .models import AssetIdColumnMapping

TARGETS = [
    ("client_asset_id", "Client asset ID (required)"),
    ("barcode", "Barcode"),
    ("site_ref", "Site asset ref"),
    ("site", "Site (code or name)"),
]
GUESS = {
    "client_asset_id": ("client asset id", "client id", "client asset no", "customer asset id", "asset id", "mas asset id"),
    "barcode": ("barcode", "bar code"),
    "site_ref": ("site asset ref", "site ref", "site asset reference", "site asset number"),
    "site": ("site", "site code", "site name"),
}
NEEDS = "Map a column to Client asset ID, and at least one of Barcode and Site asset ref."
NEEDS_SITE = "Choose the site (the file has no Site column)."

SET, SAME, CHANGE, NOT_FOUND, CONFLICT, DUPLICATE, REFUSED = (
    "set", "same", "change", "not_found", "conflict", "duplicate", "refused")
BUCKETS = [(SET, "Will set"), (SAME, "Same"), (CHANGE, "Will change"), (NOT_FOUND, "Not found"),
           (CONFLICT, "Conflict"), (DUPLICATE, "Duplicate (refused)"), (REFUSED, "Refused")]


def guess_columns(headings, client_id=None) -> dict:
    saved = {}
    if client_id:
        saved = {m.target: m.heading for m in AssetIdColumnMapping.objects.filter(client_id=client_id)
                 if m.heading in headings}
    by_text = {}
    for h in headings:
        by_text.setdefault(h.strip().lower(), h)
    return {key: saved.get(key) or next((by_text[g] for g in names if g in by_text), "") for key, names in GUESS.items()}


def save_columns(client_id, columns: dict):
    for key, _label in TARGETS:
        AssetIdColumnMapping.objects.update_or_create(client_id=client_id, target=key,
                                                      defaults={"heading": columns.get(key, "")})


def mapping_problem(columns: dict, site_id) -> str:
    if not columns.get("client_asset_id") or not (columns.get("barcode") or columns.get("site_ref")):
        return NEEDS
    if columns.get("site_ref") and not columns.get("site") and not site_id:
        return NEEDS_SITE
    return ""


def _text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))  # a number cell 1234.0 is the ID 1234
    if isinstance(value, Decimal) and value == value.to_integral():
        return str(int(value))
    return str(value if value is not None else "").strip()


@dataclass
class Row:
    number: int
    client_id: str
    barcode: str
    site_ref: str
    site_text: str
    bucket: str = ""
    asset_ref: str = ""
    asset_id: int | None = None
    old_id: str = ""
    why: str = ""

    @property
    def tickable(self) -> bool:
        return self.bucket == CHANGE

    @property
    def writes(self) -> bool:
        return self.bucket in (SET, CHANGE)


@dataclass
class Preview:
    rows: list = field(default_factory=list)
    skipped: int = 0  # blank client asset ID rows

    def bucket(self, name):
        return [r for r in self.rows if r.bucket == name]

    def counts(self) -> list:
        return [(key, label, len(self.bucket(key))) for key, label in BUCKETS]


def parse(sheet, columns: dict) -> list:
    def cell(r, key):
        head = columns.get(key)
        return _text(r.cells.get(head)) if head else ""

    out = []
    for r in sheet.rows:
        if not any(r.cells.values()):
            continue
        out.append(Row(r.number, cell(r, "client_asset_id"), cell(r, "barcode"), cell(r, "site_ref"), cell(r, "site")))
    return out


def _sites(client_id) -> dict:
    """lower code and lower name -> site id (a name shared by two sites is ambiguous: None)."""
    index: dict = {}
    for s in Site.objects.filter(client_id=client_id):
        for key in {s.code.strip().lower(), s.name.strip().lower()}:
            if key:
                index[key] = None if key in index and index[key] != s.pk else s.pk
    return index


def build_preview(rows: list, client_id: int, site_id=None) -> Preview:
    """Sort every row into a bucket. `site_id` is the site chosen on the screen (used when a row names none)."""
    barcode_field, ref_field = field_for_role(Field.Role.BARCODE), field_for_role(Field.Role.SITE_REF)
    id_field = field_for_role(Field.Role.CLIENT_ASSET_ID)
    preview = Preview()
    by_barcode: dict = {}
    by_ref: dict = {}
    held: dict = {}  # lower client asset id -> [asset]
    assets = Asset.objects.filter(site__client_id=client_id, status=Asset.Status.ACTIVE).select_related(
        "asset_class", "site")
    for a in assets:
        v = a.values or {}
        if barcode_field and v.get(barcode_field.key):
            by_barcode.setdefault(str(v[barcode_field.key]).strip().lower(), []).append(a)
        if ref_field and v.get(ref_field.key):
            by_ref.setdefault((a.site_id, str(v[ref_field.key]).strip().lower()), []).append(a)
        if id_field and v.get(id_field.key):
            held.setdefault(str(v[id_field.key]).strip().lower(), []).append(a)
    sites = _sites(client_id)
    cleaner = ValueCleaner(client_id=client_id, bulk=True)

    for row in rows:
        if not row.client_id:
            preview.skipped += 1
            continue
        preview.rows.append(row)
        by_code = by_barcode.get(row.barcode.lower(), []) if row.barcode else []
        site = site_id
        if row.site_text:
            site = sites.get(row.site_text.strip().lower(), 0)
            if not site:
                row.bucket, row.why = NOT_FOUND, f"site '{row.site_text}' is not a site of this client"
                continue
        by_site_ref = []
        if row.site_ref and site:
            by_site_ref = by_ref.get((site, row.site_ref.lower()), [])
        if len(by_code) > 1 or len(by_site_ref) > 1:
            row.bucket, row.why = CONFLICT, "the barcode or site asset ref is on more than one asset"
            continue
        a, b = (by_code[0] if by_code else None), (by_site_ref[0] if by_site_ref else None)
        if a and b and a.pk != b.pk:
            row.bucket = CONFLICT
            row.why = f"barcode is on {a.asset_ref} but site asset ref is on {b.asset_ref}"
            continue
        asset = a or b
        if asset is None:
            row.bucket = NOT_FOUND
            row.why = ("no asset with that barcode or site asset ref" if (row.barcode or row.site_ref)
                       else "the row has no barcode or site asset ref")
            continue
        row.asset_id, row.asset_ref = asset.pk, asset.asset_ref
        row.old_id = str((asset.values or {}).get(id_field.key, "") if id_field else "").strip()
        if row.old_id == row.client_id:
            row.bucket = SAME
        elif row.old_id:
            row.bucket = CHANGE
        else:
            row.bucket = SET

    # the same ID on two rows that point at different assets (or on rows of assets the file cannot identify)
    seen: dict = {}
    for r in preview.rows:
        if r.writes or r.bucket == SAME:
            seen.setdefault(r.client_id.lower(), []).append(r)
    for key, group in seen.items():
        if len({r.asset_id for r in group}) > 1:
            numbers = ", ".join(str(r.number) for r in group)
            for r in group:
                r.bucket, r.why = DUPLICATE, f"the ID {r.client_id} is on rows {numbers} of the file"
    # already held by another asset of the client (the core uniqueness rule, so the message names that asset)
    by_pk = {a.pk: a for a in assets if a.pk in {r.asset_id for r in preview.rows if r.writes}}
    for r in preview.rows:
        if not r.writes:
            continue
        try:
            cleaner.clean(by_pk[r.asset_id].asset_class, {id_field.key: r.client_id}, r.asset_id)
        except ValidationError as exc:
            r.bucket = DUPLICATE if "already used by" in exc.messages[0] else REFUSED
            r.why = exc.messages[0]
    return preview


def apply(preview: Preview, client_id: int, ticked: set) -> dict:
    """Write the ready rows (every `set`, and the `change` rows whose number is in `ticked`) in one transaction."""
    id_field = field_for_role(Field.Role.CLIENT_ASSET_ID)
    wanted = [r for r in preview.rows if r.bucket == SET or (r.bucket == CHANGE and r.number in ticked)]
    with transaction.atomic():
        for r in wanted:
            asset = Asset.objects.select_related("asset_class", "site").select_for_update().get(pk=r.asset_id)
            try:  # the core rule again, inside the transaction
                ValueCleaner(client_id=client_id).clean(asset.asset_class, {id_field.key: r.client_id}, asset.pk)
            except ValidationError as exc:
                raise ValidationError(f"Row {r.number}: {exc.messages[0]}") from exc
            asset.values = {**(asset.values or {}), id_field.key: r.client_id}
            asset.save(update_fields=["values", "updated_at"])
    return {"set": sum(1 for r in wanted if r.bucket == SET), "changed": sum(1 for r in wanted if r.bucket == CHANGE),
            "same": len(preview.bucket(SAME)), "not_found": len(preview.bucket(NOT_FOUND)),
            "conflict": len(preview.bucket(CONFLICT)), "duplicate": len(preview.bucket(DUPLICATE)),
            "refused": len(preview.bucket(REFUSED)), "skipped": preview.skipped,
            "left_unchanged": len(preview.bucket(CHANGE)) - sum(1 for r in wanted if r.bucket == CHANGE)}
