"""The source registry (stage 4a3 brief section 2): per kind, the keys a column may take.

Fixed keys are listed here; `field:<key>` (every active field) and `work_order:<code>` (every frequency)
are added from the register when the picker or a check asks.
"""
from __future__ import annotations

from sara.core.models import Field, Frequency

from .kinds import (
    ASSET_REGISTER, ASSURANCE, BILLING, BILLING_KINDS, BILLING_SUMMARY, DEFECTS, NON_ASSET_KINDS, QUOTE, ROUND_HANDOVER, SERVICE_SUMMARY,
)

ASSET = [
    ("asset_ref", "Asset ref"), ("barcode", "Barcode"), ("client_asset_id", "Client asset ID"),
    ("class", "Class"), ("class_group", "Class group"), ("subsystem", "Subsystem"),
    ("client_class_code", "Client class code"), ("client_group_code", "Client group code"),
    ("manufacturer", "Manufacturer"), ("status", "Status"), ("site_code", "Site code"),
    ("site_name", "Site name"), ("level1", "Level 1"), ("level2", "Level 2"), ("level3", "Level 3"),
    ("level4", "Level 4"), ("location_path", "Location path"), ("client_name", "Client name"),
    ("work_orders", "Work orders (all)"), ("to_capture", "To capture (what is missing)"),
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
    ("defect_id", "Defect number"), ("description", "Description"), ("severity_label", "Severity"), ("defect_category", "Defect category"),
    ("severity_rank", "Severity rank"), ("defect_status", "Defect status"),
    ("needs_inspection", "Needs inspection"), ("labour_required", "Labour required"),
    ("material_required", "Material required"), ("plant_required", "Plant required"),
    ("raised_date", "Raised date"), ("round_period", "Round period"), ("round_work_orders", "Round work orders"),
    ("contract_number", "Contract number"), ("contract_name", "Contract name"),
    ("defect_quote", "Quote number"), ("defect_quote_status", "Quote status"),
    ("rectified_on", "Rectified on"), ("rectified_note", "Rectified note"), ("closed_on", "Closed on"),
    ("closed_reason", "Closed reason"),
]
QUOTE_KEYS = [
    ("quote_labour_hours", "Quote: labour hours (as charged)"), ("quote_labour_rate", "Quote: labour rate per hour"),
    ("quote_labour_total", "Quote: labour total"), ("quote_material_qty", "Quote: material quantity"),
    ("quote_material_unit_cost", "Quote: material unit cost"), ("quote_material_total", "Quote: material total"),
    ("quote_parts_description", "Quote: parts description"), ("quote_sor_code", "Quote: SOR code"),
    ("quote_sor_description", "Quote: SOR description"), ("quote_sor_rate", "Quote: SOR rate applied"),
    ("quote_hire", "Quote: equipment hire"), ("quote_defect_total", "Quote: defect total"),
    ("quote_when", "Quote: when can work be completed"), ("quote_notes", "Quote: notes"),
]
QUOTE_HEADER = [
    ("quote_number", "Quote number"), ("quote_client_ref", "Quote client reference"),
    ("quote_issued_on", "Quote issued on"), ("quote_valid_until", "Quote valid until"),
    ("quote_total_ex_gst", "Quote total ex GST"), ("quote_gst", "Quote GST"), ("quote_total", "Quote total"),
]
ASSURANCE_KEYS = [
    ("site_code", "Site"), ("subsystem", "Subsystem"), ("group", "Group"), ("due", "Due"), ("serviced", "Serviced"),
    ("not_tested_no_access", "Not tested - no access"), ("not_tested_other", "Not tested - other"),
    ("not_reported", "Not reported"), ("coverage", "Coverage %"),
]
# Sources only an Admin may put in a layout or see in a report (4a8 A4): the internal asset ref.
ADMIN_ONLY = {"asset_ref"}
# Sources that never show in the customer view, whatever a layout lists (spec 5a.3 audience rule).
INTERNAL_ONLY = {"labour_required", "material_required", "plant_required"}
BILLING_KEYS = [
    ("contract_number", "Contract number"), ("client_wo", "Client work order"),
    ("contractor_wo", "Contractor work order"), ("asset_ref", "Asset ref"), ("class", "Class"),
    ("sor_code", "SOR code"),
    ("frequency", "Frequency"), ("description", "Description"), ("qty", "Quantity"),
    ("unit_price", "Unit price"), ("line_total", "Line total"), ("kind", "Kind (per asset / lump sum)"),
]
BILLING_SUMMARY_KEYS = [
    ("client_wo", "Client work order"), ("contractor_wo", "Contractor work order"),
    ("contract_number", "Contract number"), ("subsystem", "Subsystem"), ("class", "Class"),
    ("frequency", "Frequency"), ("variant", "Variant"), ("sor_code", "SOR code"),
    ("rate_description", "Rate description"), ("count", "Count (sum of quantity)"),
    ("unit_price", "Unit price"), ("total", "Total (sum of line totals)"),
]
SERVICE_SUMMARY_KEYS = [
    ("site_code", "Site code"), ("site_name", "Site name"), ("client_wo", "Client work order"),
    ("subsystem", "Subsystem"), ("class", "Class"), ("frequency", "Frequency"), ("serviced", "Serviced"),
    ("passed", "Passed"), ("failed", "Failed"), ("not_tested", "Not tested"),
    ("contract_number", "Contract number"), ("contract_name", "Contract name"), ("round_period", "Round period"),
]
HEADER = [
    ("client_name", "Client name"), ("site_name", "Site name"), ("site_code", "Site code"),
    ("contract_number", "Contract number"), ("contract_name", "Contract name"), ("round_period", "Round period"),
    ("work_orders", "Work orders"), ("date_serviced", "Date serviced (latest)"), ("report_date", "Report date (today)"),
    ("row_count", "Row count"),
]
HEADER_TOTAL = ("total", "Total (sum of the rows)")
HEADER_KEYS = {k for k, _ in HEADER}


def _fixed(kind: str) -> list[tuple[str, str, str]]:
    asset = [(k, label, "Asset") for k, label in ASSET]
    if kind == ROUND_HANDOVER:
        return asset + [(k, label, "Round") for k, label in ROUND]
    if kind == ASSET_REGISTER:
        return asset + [(k, label, "Asset") for k, label in REGISTER_ONLY]
    if kind == DEFECTS:
        return [(k, label, "Defect") for k, label in DEFECT] + asset
    if kind == QUOTE:
        return [(k, label, "Defect") for k, label in DEFECT] + [(k, label, "Quote") for k, label in QUOTE_KEYS] + asset
    if kind == BILLING:
        return [(k, label, "Billing line") for k, label in BILLING_KEYS]
    if kind == BILLING_SUMMARY:
        return [(k, label, "Billing summary") for k, label in BILLING_SUMMARY_KEYS]
    if kind == SERVICE_SUMMARY:
        return [(k, label, "Service summary") for k, label in SERVICE_SUMMARY_KEYS]
    if kind == ASSURANCE:
        return [(k, label, "Assurance") for k, label in ASSURANCE_KEYS]
    return []


def asset_kind(kind: str) -> bool:
    return kind not in NON_ASSET_KINDS


def sources_for(kind: str) -> list[tuple[str, str, str]]:
    """[(key, label, group)] in picker order: the fixed keys, then the active fields and the frequencies."""
    out = _fixed(kind)
    if asset_kind(kind):
        out += [(f"field:{f.key}", f.label, "Fields") for f in Field.objects.filter(active=True).order_by("order", "label")]
        out += [(f"work_order:{c}", f"Work order for {c}", "Work orders")
                for c in Frequency.objects.order_by("months").values_list("code", flat=True)]
    return out


def header_keys(kind: str) -> set[str]:
    """Header sources of a template kind: the common ones, plus `total` on the billing kinds (11.7)."""
    return (HEADER_KEYS | ({HEADER_TOTAL[0]} if kind in BILLING_KINDS else set())
            | ({k for k, _ in QUOTE_HEADER} if kind == QUOTE else set()))


def header_sources(kind: str = "") -> list[tuple[str, str, str]]:
    items = HEADER + ([HEADER_TOTAL] if kind in BILLING_KINDS else []) + (QUOTE_HEADER if kind == QUOTE else [])
    return [(k, label, "Header") for k, label in items]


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
    for k, label, _ in sources_for(kind) + header_sources(kind):
        if k == key:
            return label
    return key
