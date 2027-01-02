"""Test helpers for the report layouts (4a8): add a source column to a client's layout, find a column by heading."""
from sara.modules.customer_reports import kinds
from sara.modules.customer_reports.models import CustomerTemplate, TemplateColumn
from sara.modules.customer_reports.xlsx import col_letters


def add_source(client_id: int, source: str, report: str = kinds.ASSET_REGISTER, heading: str = "") -> TemplateColumn:
    """Append a column to the client's default layout of `report` (created first if the client has none)."""
    from sara.modules.customer_reports import api

    layout = api.report_layout(client_id, report)
    n = layout.columns.count()
    return TemplateColumn.objects.create(template=layout, letter=col_letters(n + 1), source_key=source, heading=heading)


def index_of(report: dict, heading: str, section: int = 0) -> int:
    return report["sections"][section]["columns"].index(heading)


def layout_of(client_id: int, report: str = kinds.ASSET_REGISTER) -> CustomerTemplate:
    return CustomerTemplate.objects.get(client_id=client_id, layout_report=report, is_default=True)
