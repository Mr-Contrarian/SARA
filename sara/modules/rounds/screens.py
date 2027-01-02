"""Declared screens of the rounds module (stage 3a brief section 7)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen, Panel, RecordScreen  # noqa: F401 (Column, ListScreen used below)

ROUND_LIST = ListScreen(
    key="rounds.rounds",
    title="Rounds",
    help_key="round-generator.overview",
    columns=[
        Column("round", "Round"),
        Column("site", "Site"),
        Column("client", "Client"),
        Column("contract", "Contract"),
        Column("frequencies", "Frequencies"),
        Column("copies", "Copies", numeric=True),
        Column("assets", "Assets", numeric=True),
        Column("due", "Due back"),
        Column("status", "Status"),
    ],
    default_columns=["round", "site", "client", "contract", "frequencies", "copies", "due", "status"],
)

ROUND_RECORD = RecordScreen(
    key="rounds.round",
    panels=[
        Panel("summary", "Summary", "rounds/panels/summary.html", required=True, help_key="round-generator.overview"),
        Panel("copies", "Workbook copies", "rounds/panels/copies.html", help_key="round-generator.copies"),
        Panel("numbers", "Work order numbers", "rounds/panels/numbers.html", help_key="round-generator.work-order-numbers"),
        Panel("allocation", "Allocation", "rounds/panels/allocation.html", help_key="round-generator.allocating-assets"),
        Panel("history", "History", "rounds/panels/history.html", help_key="getting-around.record-screens"),
    ],
)


def _columns_url(template):
    from django.urls import reverse

    return reverse("rounds:template_columns", args=[template.pk])


SHEET_TEMPLATES = ListScreen(
    key="rounds.sheet_templates", title="Sheet templates", help_key="sheet-designer.using-the-templates-screen",
    columns=[Column("name", "Name"), Column("contract", "Contract"), Column("version", "Version", numeric=True),
             Column("active", "Active"), Column("columns", "Columns", numeric=True)],
    default_columns=["name", "contract", "version", "active", "columns"],
    model="rounds.SheetTemplate", panel_form="sara.modules.rounds.forms.SheetTemplateForm", can_delete=True,
    row_url=_columns_url,
    display={"contract": lambda o: o.contract.number, "columns": lambda o: str(o.fields.filter(hidden=False).count())},
)

TEMPLATE_COLUMNS = ListScreen(
    key="rounds.template_columns", title="Template columns", help_key="sheet-designer.using-the-columns-screen",
    columns=[Column("key", "Column"), Column("label", "Label"), Column("hidden", "Hidden"),
             Column("required", "Required"), Column("read_only", "Read only")],
    default_columns=["key", "label", "hidden", "required", "read_only"],
    model="rounds.TemplateField", editable=("label", "hidden", "required", "read_only"), can_add=True,
    add_fields=("key", "label", "hidden", "required", "read_only"), order_field="order", can_delete=True,
)


def register_all():
    """Register the module's screens once (safe to call again)."""
    for screen in (ROUND_LIST, ROUND_RECORD, SHEET_TEMPLATES, TEMPLATE_COLUMNS):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
