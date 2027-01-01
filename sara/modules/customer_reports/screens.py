"""Declared screens of the customer_reports module (stage 4a3 brief 5; spec 11c rules 7 and 8)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen, Panel, RecordScreen

TEMPLATE_LIST = ListScreen(
    key="customer_reports.templates",
    title="Customer templates",
    help_key="customer-templates.overview",
    columns=[
        Column("name", "Template"), Column("client", "Client"), Column("kind", "Kind"), Column("sheet", "Sheet"),
        Column("version", "Version", numeric=True), Column("active", "Status"),
    ],
    default_columns=["name", "client", "kind", "version", "active"],
)

TEMPLATE_RECORD = RecordScreen(
    key="customer_reports.template",
    panels=[
        Panel("summary", "Template", "customer_reports/panels/summary.html", required=True,
              help_key="customer-templates.upload-and-choose-the-sheet"),
        Panel("columns", "Columns", "customer_reports/panels/columns.html", help_key="customer-templates.map-the-columns"),
        Panel("headers", "Header cells", "customer_reports/panels/headers.html", help_key="customer-templates.header-cells"),
        Panel("filter", "Leave out rows", "customer_reports/panels/filter.html", help_key="customer-templates.leave-out-rows"),
        Panel("actions", "Replace, copy and preview", "customer_reports/panels/actions.html",
              help_key="customer-templates.replace-copy-and-preview"),
    ],
)


def register_all():
    """Register the module's screens once (safe to call again)."""
    for screen in (TEMPLATE_LIST, TEMPLATE_RECORD):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
