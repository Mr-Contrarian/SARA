"""Declared screens of the returns module (stage 3b-2 brief section 7)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen, Panel, RecordScreen

RETURN_LIST = ListScreen(
    key="returns.returns",
    title="Returns",
    help_key="return-review.overview",
    columns=[
        Column("round", "Round"),
        Column("site", "Site"),
        Column("copy", "Copy", numeric=True),
        Column("uploaded_by", "Uploaded by"),
        Column("uploaded_at", "Uploaded"),
        Column("exceptions_left", "Exceptions left", numeric=True),
        Column("status", "Status"),
    ],
    default_columns=["round", "site", "copy", "uploaded_by", "uploaded_at", "exceptions_left", "status"],
)

RETURN_RECORD = RecordScreen(
    key="returns.return",
    panels=[
        Panel("summary", "Summary", "returns/panels/summary.html", required=True, help_key="return-review.overview"),
        Panel("exceptions", "Exceptions", "returns/panels/exceptions.html", help_key="return-review.exceptions"),
        Panel("new_assets", "New assets", "returns/panels/new_assets.html", help_key="return-review.approving"),
        Panel("changes", "Changes", "returns/panels/changes.html", help_key="return-review.approving"),
        Panel("results", "Results", "returns/panels/results.html", help_key="return-review.approving"),
        Panel("defects", "Defects", "returns/panels/defects.html", help_key="return-review.approving"),
        Panel("not_reported", "Not reported", "returns/panels/not_reported.html",
              help_key="return-review.not-reported-assets"),
        Panel("history", "History", "returns/panels/history.html", help_key="getting-around.record-screens"),
    ],
)


def register_all():
    for screen in (RETURN_LIST, RETURN_RECORD):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
