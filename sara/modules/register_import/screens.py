"""Declared screens of the register import (stage 4a4 brief 5; spec 11c rules 7 and 8)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen

RUN_LIST = ListScreen(
    key="register_import.runs",
    title="Import register",
    help_key="import-register.overview",
    columns=[
        Column("file", "File"), Column("site", "Site"), Column("client", "Client"), Column("user", "User"),
        Column("status", "Status"), Column("assets", "Assets", numeric=True), Column("skipped", "Skipped", numeric=True),
        Column("created", "Uploaded"),
    ],
    default_columns=["file", "site", "user", "status", "assets", "skipped", "created"],
)


def register_all():
    """Register the module's screens once (safe to call again)."""
    try:
        screens.get(RUN_LIST.key)
    except KeyError:
        screens.register(RUN_LIST)
