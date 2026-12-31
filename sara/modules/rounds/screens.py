"""Declared screens of the rounds module (stage 3a brief section 7)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen, Panel, RecordScreen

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


def register_all():
    """Register the module's screens once (safe to call again)."""
    for screen in (ROUND_LIST, ROUND_RECORD):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
