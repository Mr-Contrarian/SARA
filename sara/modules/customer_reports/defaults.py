"""Default report layouts (4a8 A4): what each report shows until a coordinator changes it.

Pure functions over plain model classes, so the data migration can call them with the historical models and the
app can call them with the real ones. Nothing here imports a model.
"""
from __future__ import annotations

import re

from . import kinds
from .xlsx import col_letters

# Field roles the default register names in its fixed lead-in (brief A4); every other customer field follows.
LEAD_ROLES = ("description", "serial", "model")  # barcode and make have their own sources
REGISTER_ROLES = LEAD_ROLES + ("barcode", "manufacturer")
SERVICE_TAG = re.compile(r"service[ _-]?tag", re.I)
LOOKUP_STYLE = re.compile(r"(^|[^a-z])(ip|sys|mac)([^a-z]|$)", re.I)  # IP/SYS and MAC style fields
NUMBER_SOURCES = {
    "severity_rank", "due", "serviced", "passed", "failed", "not_tested", "not_tested_no_access", "not_tested_other",
    "not_reported",
}
DATE_SOURCES = {"last_serviced", "raised_date"}


def _col(source, heading=""):
    output = "date" if source in DATE_SOURCES else "number" if source in NUMBER_SOURCES else "text"
    col = {"source_key": source, "heading": heading, "output_type": output}
    if source == "location_path":  # the report's path: levels only, joined by " / " (the column's own Join with)
        col.update(join_with=" / ", path_include_site=False)
    if source == "work_orders":  # today's register output: the numbers joined by "; " (the column's own Join with)
        col["join_with"] = "; "
    return col


def _role_field(fields, role):
    return next((f for f in fields if f.role == role), None)


def _is_tag(field) -> bool:
    return bool(SERVICE_TAG.search(field.key) or SERVICE_TAG.search(field.label))


def _register(fields) -> list[dict]:
    cols = [_col("location_path", "Location"), _col("class")]
    for role, source, heading in (("description", "", ""), ("barcode", "barcode", ""), ("serial", "", ""),
                                  ("manufacturer", "manufacturer", "Make"), ("model", "", "")):
        if source:
            cols.append(_col(source, heading))
        elif (f := _role_field(fields, role)) is not None:
            cols.append(_col(f"field:{f.key}", heading))
    cols += [_col("status"), _col("last_serviced"), _col("work_orders")]
    rest = [f for f in fields if f.audience == "customer" and f.role not in REGISTER_ROLES]
    cols += [_col(f"field:{f.key}") for f in rest if not _is_tag(f)]
    cols += [_col(f"field:{f.key}") for f in rest if _is_tag(f)]  # the service tag last
    return cols


def _lookup(fields) -> list[dict]:
    cols = [_col("class")]
    for role, source in (("description", ""), ("barcode", "barcode"), ("serial", ""), ("manufacturer", "manufacturer"),
                         ("model", "")):
        if source:
            cols.append(_col(source, "Make" if source == "manufacturer" else ""))
        elif (f := _role_field(fields, role)) is not None:
            cols.append(_col(f"field:{f.key}"))
    styled = [f for f in fields if f.role not in REGISTER_ROLES + ("condition",)
              and (LOOKUP_STYLE.search(f.key) or LOOKUP_STYLE.search(f.label))]
    cols += [_col(f"field:{f.key}") for f in styled]
    if (f := _role_field(fields, "condition")) is not None:
        cols.append(_col(f"field:{f.key}"))
    cols.append(_col("status"))
    return cols


DEFECT_COLUMNS = [
    ("severity_rank", "Priority"), ("severity_label", "Severity"), ("contract_name", "Contract"), ("description", ""),
    ("location_path", "Location"), ("defect_status", "Status"), ("needs_inspection", ""), ("round_period", "Round"),
    ("raised_date", "Raised"), ("defect_quote", "Quote"), ("defect_quote_status", "Quote status"),
    ("material_required", ""), ("labour_required", ""), ("plant_required", ""),
]
SERVICE_SUMMARY_COLUMNS = [
    ("site_code", "Site"), ("client_wo", "Client WO"), ("subsystem", ""), ("class", ""), ("frequency", ""),
    ("serviced", ""), ("passed", ""), ("failed", ""), ("not_tested", ""),
]
ASSURANCE_COLUMNS = [
    ("site_code", ""), ("subsystem", ""), ("group", ""), ("due", ""), ("serviced", ""), ("not_tested_no_access", ""),
    ("not_tested_other", ""), ("not_reported", ""), ("coverage", ""),
]


def default_spec(report: str, fields) -> dict:
    """{columns: [{source_key, heading, output_type}], sort, group_by, offered_filters} of a report's default layout.
    `fields` are the active Fields in shown order (key, label, role, audience)."""
    fields = list(fields)
    if report == kinds.ASSET_REGISTER:
        columns, sort, group_by = _register(fields), [{"source": "location_path"}, {"source": "class"}], ""
    elif report == kinds.ASSET_LOOKUP:
        columns, sort, group_by = _lookup(fields), [], ""
    elif report == kinds.DEFECTS:
        columns = [_col(s, h) for s, h in DEFECT_COLUMNS]
        sort, group_by = [{"source": "severity_rank"}, {"source": "location_path"}], ""
    elif report == kinds.SERVICE_SUMMARY:
        columns, sort, group_by = [_col(s, h) for s, h in SERVICE_SUMMARY_COLUMNS], [], "site_code"
    elif report == kinds.ASSURANCE:
        columns, sort, group_by = [_col(s, h) for s, h in ASSURANCE_COLUMNS], [], ""
    else:
        raise KeyError(report)
    return {"columns": columns, "sort": sort, "group_by": group_by,
            "offered_filters": [k for k, _ in kinds.LAYOUT_FILTERS[report]]}


def create_defaults(Template, Column, Field, client_id: int, reports=None) -> int:
    """Create the client's missing default layouts (and their columns); returns how many were made. Works on the
    real models and on a migration's historical ones (no save() hooks are relied on)."""
    fields = list(Field.objects.filter(active=True).order_by("order", "key"))
    made = 0
    for report, label in kinds.LAYOUT_REPORTS:
        if reports is not None and report not in reports:
            continue
        if Template.objects.filter(client_id=client_id, layout_report=report, is_default=True).exists():
            continue
        spec = default_spec(report, fields)
        name = label
        if Template.objects.filter(client_id=client_id, name=name).exists():
            name = f"{label} (layout)"
        template = Template.objects.create(
            client_id=client_id, name=name, kind=kinds.LAYOUT_KIND[report], layout_report=report, is_default=True,
            sort=spec["sort"], group_by=spec["group_by"], offered_filters=spec["offered_filters"])
        Column.objects.bulk_create([
            Column(template=template, letter=col_letters(n), **col) for n, col in enumerate(spec["columns"], start=1)])
        made += 1
    return made
