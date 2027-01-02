"""Public api of customer_reports (stage 4a3). Nothing but the demo imports this module (brief 10.9)."""
from __future__ import annotations

import re

from django.db import transaction

from sara.core.models import Field

from . import defaults, filler, kinds, rows, sources
from .errors import FillRefused
from .models import CustomerTemplate, TemplateFill
from .xlsx import col_letters

__all__ = ["fill", "file_name", "delete_client_templates", "FillRefused", "layout_sources", "get_layout", "layouts_for",
           "layout_columns", "save_as_new", "ensure_default_layouts", "report_layout", "render_layout", "register_rows",
           "defect_rows", "service_summary_rows"]


def file_name(template: CustomerTemplate, name_parts: tuple[str, str]) -> str:
    """`<template name>_<site code or client code>_<period or date>.xlsx`, spaces and `/` to `-`."""
    stem = "_".join([template.name, *[p for p in name_parts if p]])
    return re.sub(r"[ /]", "-", stem) + ".xlsx"


def filter_text(template: CustomerTemplate) -> str:
    """`<source label> is <v1>, <v2>`, or "" without a filter (4a5-1b brief 2.4)."""
    if not template.filter_source:
        return ""
    label = sources.label_of(template.kind, template.filter_source)
    return f"{label} is {', '.join(template.filter_values)}"


def fill(template_id: int, scope: dict, user=None) -> tuple[bytes, dict]:
    """Fill the customer's template from the scope; returns (xlsx bytes, fill report).

    Scope per kind: round_handover {round_id}; asset_register {site_id, contract_id=None};
    defects {site_id, contract_id=None, group_id=None, building='', status='open', max_rank=None};
    billing {round_id}. Raises FillRefused with a message fit to show.
    """
    template = CustomerTemplate.objects.select_related("client").filter(pk=template_id).first()
    if template is None:
        raise FillRefused("That template does not exist.")
    if template.layout_report:
        raise FillRefused("A report layout has no workbook to fill; it shapes the report page.")
    leave_out = (template.filter_source, template.filter_values) if template.filter_source else None
    data = rows.build(template.kind, scope, leave_out)
    if data.client_id != template.client_id:
        raise FillRefused("The template belongs to another client than the scope.")
    blob, report = filler.fill_template(template, data)
    report["file_name"] = file_name(template, data.name_parts)
    report["left_out"] = data.left_out
    if data.missing:
        report["missing"] = data.missing
    report["filter"] = filter_text(template)
    with transaction.atomic():
        TemplateFill.objects.create(
            template=template, template_version=template.version, user=user if getattr(user, "pk", None) else None,
            scope=scope, report=report)
    return blob, report


# -- report layouts (4a8 A1 to A3) -----------------------------------------------------------------
def layout_sources(report: str, *, admin: bool = False, customer: bool = False) -> list[tuple[str, str, str]]:
    """[(key, label, group)] a layout of `report` may use. The internal asset ref is for Admins only, and internal
    fields never appear in the customer view whatever the layout says (spec 5a.3 audience rule)."""
    kind = kinds.LAYOUT_KIND[report]
    return [s for s in sources.sources_for(kind) if _source_allowed(s[0], admin, customer)]


def _source_allowed(key: str, admin: bool, customer: bool) -> bool:
    if customer and key in sources.INTERNAL_ONLY:
        return False
    if key in sources.ADMIN_ONLY and not admin:
        return False
    if key.startswith("field:") and customer:
        return Field.objects.filter(key=key[6:], audience=Field.Audience.CUSTOMER).exists()
    return True


def get_layout(client_id: int, report: str, layout_id: int | None = None) -> CustomerTemplate | None:
    """The client's default layout of `report`, or the saved copy `layout_id` (which must be the client's)."""
    qs = CustomerTemplate.objects.filter(client_id=client_id, layout_report=report, active=True)
    return qs.filter(pk=layout_id).first() if layout_id else qs.filter(is_default=True).first()


def layouts_for(client_id: int, report: str = "") -> list[CustomerTemplate]:
    """The client's layouts, the default first then the copies by name; the Reports list shows the copies."""
    qs = CustomerTemplate.objects.filter(client_id=client_id, active=True).exclude(layout_report="")
    if report:
        qs = qs.filter(layout_report=report)
    return sorted(qs, key=lambda t: (t.layout_report, not t.is_default, t.name))


def layout_columns(template: CustomerTemplate, *, admin: bool = False, customer: bool = False) -> list[dict]:
    """The layout's columns in order as {key, heading, column} for the report builders. A column whose source the
    viewer may not see is dropped; a blank heading is the source's label."""
    return columns_from(template, template.columns.order_by("pk"), admin=admin, customer=customer)


def ordered_columns(template: CustomerTemplate):
    return list(template.columns.order_by("pk"))


def columns_from(template: CustomerTemplate, columns, *, admin: bool = False, customer: bool = False) -> list[dict]:
    """`layout_columns` for any list of column objects (the editor previews columns it has not saved yet)."""
    out = []
    for col in columns:
        if col.parts is None and not col.source_key and not col.fixed_text:
            continue
        if col.source_key and not _source_allowed(col.source_key, admin, customer):
            continue
        heading = col.heading or (sources.label_of(template.kind, col.source_key) if col.source_key else col.fixed_text)
        out.append({"key": col.source_key, "heading": heading, "column": col})
    return out


def report_layout(client_id: int, report: str, layout_id: int | None = None) -> CustomerTemplate:
    """The layout a report page uses: the saved copy `layout_id` of this client's, else the client's default. A client
    with no default layout gets its defaults made first (a client made while the receiver was off)."""
    layout = get_layout(client_id, report, layout_id)
    if layout is None and layout_id:
        layout = get_layout(client_id, report)
    if layout is None:
        ensure_default_layouts(client_id)
        layout = get_layout(client_id, report)
    if layout is None:
        raise FillRefused("This client has no layout for this report.")
    return layout


def render_layout(layout: CustomerTemplate, data_rows: list[dict], *, admin: bool = False, customer: bool = False) -> dict:
    """One report section (heading, columns, rows, bold, keys) from the layout and the report's source rows."""
    from . import render

    return render.build_section(layout, layout_columns(layout, admin=admin, customer=customer), data_rows)


def register_rows(site_id: int, *, levels=(), group_id=None, status="", asset_filters=None) -> list[dict]:
    """Source rows of the Asset Register for a site, narrowed as the report's filters narrow it."""
    return rows.asset_register(site_id, None, None, asset_filters, levels=levels, group_id=group_id, status=status).rows


def defect_rows(site_id: int, **filters) -> list[dict]:
    """Source rows of the Defect Report (filters: contract_id, group_id, building, status, max_rank)."""
    return rows.defects({"site_id": site_id, **filters}).rows


def service_summary_rows(client_id: int, contract_id=None, site_ids=None, date_from=None, date_to=None) -> list[dict]:
    return rows.service_summary_rows(client_id, contract_id, site_ids, date_from, date_to)


def ensure_default_layouts(client_id: int) -> int:
    """Create the client's missing default layouts from the active fields; returns how many were made."""
    from .models import TemplateColumn

    return defaults.create_defaults(CustomerTemplate, TemplateColumn, Field, client_id)


@transaction.atomic
def save_as_new(layout_id: int, name: str) -> CustomerTemplate:
    """Copy a layout and its columns under a new name ("Save as new report"). The copy is never the default."""
    src = CustomerTemplate.objects.get(pk=layout_id, layout_report__gt="")
    name = name.strip()
    if not name:
        raise FillRefused("Give the new report a name.")
    if CustomerTemplate.objects.filter(client_id=src.client_id, name=name).exists():
        raise FillRefused(f"This client already has a report or template called '{name}'.")
    new = CustomerTemplate.objects.create(
        client_id=src.client_id, name=name, kind=src.kind, layout_report=src.layout_report, is_default=False,
        sort=src.sort, group_by=src.group_by, offered_filters=src.offered_filters)
    for col in src.columns.order_by("pk"):
        col.pk = None
        col.template = new
        col.save()
    return new


@transaction.atomic
def reset_layout(layout_id: int) -> CustomerTemplate:
    """Put a layout back to the shipped default (columns, sort, group by, offered filters); its name stays."""
    from .models import TemplateColumn

    layout = CustomerTemplate.objects.get(pk=layout_id, layout_report__gt="")
    spec = defaults.default_spec(layout.layout_report, Field.objects.filter(active=True).order_by("order", "key"))
    layout.columns.all().delete()
    layout.sort, layout.group_by, layout.offered_filters = spec["sort"], spec["group_by"], spec["offered_filters"]
    layout.save()
    TemplateColumn.objects.bulk_create([
        TemplateColumn(template=layout, letter=col_letters(n), **col) for n, col in enumerate(spec["columns"], start=1)])
    return layout


def delete_client_templates(client_id: int) -> int:
    """Delete a client's templates with their files (demo reset); returns how many."""
    count = 0
    for template in CustomerTemplate.objects.filter(client_id=client_id):
        file = template.file
        template.delete()
        if file:
            file.delete(save=False)
        count += 1
    return count


def lookup_card(asset_id: int, *, admin: bool = False, customer: bool = False) -> dict:
    """The fields of the client's Asset lookup layout for one asset: {location, fields: [(heading, text)], wos}."""
    from sara.core.models import Asset

    site = Asset.objects.select_related("site").get(pk=asset_id).site
    layout = report_layout(site.client_id, kinds.ASSET_LOOKUP)
    source = rows.asset_row(asset_id)
    section = render_layout(layout, [source], admin=admin, customer=customer)
    cells = section["rows"][0] if section["rows"] else []
    return {"fields": [(h, "" if v is None else v) for h, v in zip(section["columns"], cells)],
            "work_orders": list(source.get("work_orders") or []), "last_serviced": source.get("last_serviced") or ""}
