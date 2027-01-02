"""Setup package providers (spec 11a rule 7, stage 4d brief 1).

A module that owns a section of a setup package registers a provider in `sara_module["package_providers"]`: a dotted
path to a `Provider` subclass (or instance). Core owns this entry point and the core sections; the `packages` module
owns the file format and the screens and reads providers only through `registry.package_providers()`.

Provider interface
------------------
    key          section key, unique across all providers (also the JSON file name)
    layer        "definitions" or "client"
    label        what the screen shows
    depends      keys of the sections this one refers to (they are exported and imported first)
    export(scope) -> rows            JSON-native dicts, written by natural key (never database ids), sorted
    preview(rows, install) -> [{"key", "label", "status": new|same|clash, "diff": [{"field", "mine", "file"}]}]
    apply(rows, choices, install) -> {"new", "updated", "kept", "same"}

`scope` and `install["scope"]` are None for definitions and {"client": code} for client setup. `choices` maps a row key
(or "*" for every row of the section) to "file" (use the file's values) or "mine" (keep, the default). The import rule
(brief 1.3): new rows are added; a clash is left alone unless "file" is chosen; nothing is ever deleted.
"""
import json

from django.core.exceptions import ValidationError

DEFINITIONS = "definitions"
CLIENT = "client"
LAYERS = (DEFINITIONS, CLIENT)
USE_FILE = "file"
KEEP_MINE = "mine"


class PackageError(Exception):
    """A problem with a package file or its content, worded for the person reading the screen."""


class ImportFailure(PackageError):
    """A row that could not be applied; the whole import is rolled back."""


def canon(value):
    """A stable text form of a JSON value, for comparing rows."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def show(value):
    """A value as the preview screen shows it."""
    if value is None or value == "":
        return "(blank)"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, dict)):
        return canon(value)
    return str(value)


def choice_for(choices, key):
    """The choice for one row: its own, else the section's \"*\", else keep mine."""
    choices = choices or {}
    return choices.get(key) or choices.get("*") or KEEP_MINE


# Dotted paths of the sections core owns (listed by sara.core.package_sections).
CORE_PROVIDERS = [
    "sara.core.package_sections.ClassTree",
    "sara.core.package_sections.Frequencies",
    "sara.core.package_sections.ValueListGroups",
    "sara.core.package_sections.ValueLists",
    "sara.core.package_sections.Fields",
    "sara.core.package_sections.SeverityPresets",
    "sara.core.package_client.Clients",
    "sara.core.package_client.ClientClassCodes",
    "sara.core.package_client.Sites",
    "sara.core.package_client.Locations",
    "sara.core.package_client.Technicians",
    "sara.core.package_client.Contracts",
]


def scope_of(install):
    return (install or {}).get("scope")


def save_model(obj, *, validate=True):
    """Clean and save one object; a validation problem becomes the text the import failure shows."""
    try:
        if validate:
            obj.full_clean()
        obj.save()
    except ValidationError as exc:
        raise PackageError("; ".join(exc.messages)) from exc
    return obj


class Provider:
    """One section. Subclasses give `export`, `row_key` and `write`; preview and apply follow from them."""

    key = ""
    layer = DEFINITIONS
    label = ""
    description = ""
    depends = ()

    def export(self, scope=None):
        raise NotImplementedError

    def row_key(self, row):
        raise NotImplementedError

    def row_label(self, row):
        return self.row_key(row)

    def write(self, row, existing, install):
        """Create the row (existing is None) or bring the existing one to the file's values. Never delete."""
        raise NotImplementedError

    # -- generic part ----------------------------------------------------------------------------------------------
    def normal(self, row):
        """The row in its one canonical form: list order that carries no meaning is sorted. Preview and apply compare
        the file's rows and this install's export only through it, so a file written by another version, or by hand,
        compares by meaning and not by accident of order. Order that means something (tasks) is left alone."""
        return row

    def current(self, install=None):
        return {self.row_key(r): self.normal(r) for r in self.export(scope_of(install))}

    def _file_rows(self, rows):
        seen = {}
        for row in rows:
            key = self.row_key(row)
            if key in seen:
                raise PackageError(f"{self.label}: '{key}' appears twice in the file.")
            seen[key] = self.normal(json.loads(canon(row)))
        return seen

    def preview(self, rows, install=None):
        mine = self.current(install)
        out = []
        for key, row in self._file_rows(rows).items():
            have = mine.get(key)
            if have is None:
                status, diff = "new", []
            else:
                diff = [
                    {"field": f, "mine": show(have.get(f)), "file": show(row.get(f))}
                    for f in sorted(set(row) | set(have)) if canon(have.get(f)) != canon(row.get(f))
                ]
                status = "clash" if diff else "same"
            out.append({"key": key, "label": self.row_label(row), "status": status, "diff": diff})
        return out

    def apply(self, rows, choices=None, install=None):
        mine = self.current(install)
        counts = {"new": 0, "updated": 0, "kept": 0, "same": 0}
        for key, row in self._file_rows(rows).items():
            have = mine.get(key)
            try:
                if have is None:
                    self.write(row, None, install)
                    counts["new"] += 1
                elif canon(have) == canon(row):
                    counts["same"] += 1
                elif choice_for(choices, key) == USE_FILE:
                    self.write(row, have, install)
                    counts["updated"] += 1
                else:
                    counts["kept"] += 1
            except PackageError as exc:
                raise ImportFailure(f"{self.label}, row '{self.row_label(row)}': {exc}") from exc
            except Exception as exc:  # any failing row names itself and rolls the import back
                raise ImportFailure(f"{self.label}, row '{self.row_label(row)}': {exc}") from exc
        return counts
