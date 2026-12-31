"""The source registry (stage 4a3 brief section 2): per kind, the keys a column may take.

Fixed keys are listed here; `field:<key>` (every active field) and `work_order:<code>` (every frequency)
are added from the register when the picker or a check asks.
"""
from __future__ import annotations

from sara.core.models import Field, Frequency

from .kinds import ASSET_REGISTER, BILLING, DEFECTS, ROUND_HANDOVER

ASSET = [
    ("asset_ref", "Asset ref"), ("barcode", "Barcode"), ("client_asset_id", "Client asset ID"),
    ("class", "Class"), ("class_group", "Class group"), ("subsystem", "Subsystem"),
    ("client_class_code", "Client class code"), ("client_group_code", "Client group code"),
    ("manufacturer", "Manufacturer"), ("status", "Status"), ("site_code", "Site code"),
    ("site_name", "Site name"), ("level1", "Level 1"), ("level2", "Level 2"), ("level3", "Level 3"),
    ("level4", "Level 4"), ("location_path", "Location path"), ("client_name", "Client name"),
    ("work_orders", "Work orders (all)"),
]
REGISTER_ONLY = [("last_serviced", "Last serviced")]
ROUND = [
    ("result", "Result"), ("serviced_yes_no", "Serviced (Yes/No)"), ("defect_yes_no", "Defect raised (Yes/No)"),
    ("date_serviced", "Date serviced"), ("technician_names", "Technician names"),
    ("technician_initials", "Technician initials"), ("tech_notes", "Technician notes"),
    ("round_period", "Round period"), ("frequencies", "Frequencies serviced"),
    ("contract_number", "Contract number"), ("contract_name", "Contract name"), ("is_new", "New asset (Yes/No)"),
]
DEFECT = [
    ("defect_id", "Defect ID"), ("description", "Description"), ("severity_label", "Severity"),
    ("severity_rank", "Severity rank"), ("defect_status", "Defect status"),
    ("needs_inspection", "Needs inspection"), ("labour_required", "Labour required"),
    ("material_required", "Material required"), ("plant_required", "Plant required"),
    ("raised_date", "Raised date"), ("round_period", "Round period"), ("round_work_orders", "Round work orders"),
    ("contract_number", "Contract number"), ("contract_name", "Contract name"),
]
BILLING_KEYS = [
    ("contract_number", "Contract number"), ("client_wo", "Client work order"),
    ("contractor_wo", "Contractor work order"), ("asset_ref", "Asset ref"), ("class", "Class"),
    ("frequency", "Frequency"), ("description", "Description"), ("quantity", "Quantity"),
    ("unit_price", "Unit price"), ("line_total", "Line total"), ("kind", "Kind (per asset / lump sum)"),
]
HEADER = [
    ("client_name", "Client name"), ("site_name", "Site name"), ("site_code", "Site code"),
    ("contract_number", "Contract number"), ("contract_name", "Contract name"), ("round_period", "Round period"),
    ("work_orders", "Work orders"), ("date_serviced", "Date serviced (latest)"), ("report_date", "Report date (today)"),
    ("row_count", "Row count"),
]
HEADER_KEYS = {k for k, _ in HEADER}


def _fixed(kind: str) -> list[tuple[str, str, str]]:
    asset = [(k, label, "Asset") for k, label in ASSET]
    if kind == ROUND_HANDOVER:
        return asset + [(k, label, "Round") for k, label in ROUND]
    if kind == ASSET_REGISTER:
        return asset + [(k, label, "Asset") for k, label in REGISTER_ONLY]
    if kind == DEFECTS:
        return [(k, label, "Defect") for k, label in DEFECT] + asset
    if kind == BILLING:
        return [(k, label, "Billing line") for k, label in BILLING_KEYS]
    return []


def asset_kind(kind: str) -> bool:
    return kind != BILLING


def sources_for(kind: str) -> list[tuple[str, str, str]]:
    """[(key, label, group)] in picker order: the fixed keys, then the active fields and the frequencies."""
    out = _fixed(kind)
    if asset_kind(kind):
        out += [(f"field:{f.key}", f.label, "Fields") for f in Field.objects.filter(active=True).order_by("order", "label")]
        out += [(f"work_order:{c}", f"Work order for {c}", "Work orders")
                for c in Frequency.objects.order_by("months").values_list("code", flat=True)]
    return out


def header_sources() -> list[tuple[str, str, str]]:
    return [(k, label, "Header") for k, label in HEADER]


def is_source(kind: str, key: str) -> bool:
    if any(key == k for k, _, _ in _fixed(kind)):
        return True
    if not asset_kind(kind):
        return False
    if key.startswith("field:"):
        return Field.objects.filter(key=key[6:], active=True).exists()
    if key.startswith("work_order:"):
        return Frequency.objects.filter(code=key[11:]).exists()
    return False


def label_of(kind: str, key: str) -> str:
    for k, label, _ in sources_for(kind) + header_sources():
        if k == key:
            return label
    return key
