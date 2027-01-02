"""Saved register import mappings as a client layer package section (stage 4d brief 3)."""
from sara.core.package_keys import install_client, plain, scope_client, upsert
from sara.core.packages import CLIENT, Provider

from .models import ImportAlias, ImportColumn, ImportMapping

NAMES = ("heading_row", "gap_text", "repeated_barcodes", "substitute_column")


class RegisterMappings(Provider):
    key, layer, label = "register_import_mappings", CLIENT, "Register import mappings"
    description = "The saved column mappings and value aliases of the register import."
    depends = ("clients",)

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        out = []
        for m in ImportMapping.objects.filter(client=client).order_by("name"):
            out.append({
                "name": m.name, **plain(m, NAMES),
                "columns": sorted(({"heading": c.heading, "target": c.target} for c in m.columns.all()),
                                  key=lambda c: (c["target"], c["heading"])),
                "aliases": sorted(({"kind": a.kind, "field_key": a.field_key, "source_text": a.source_text,
                                    "target": a.target} for a in m.aliases.all()),
                                  key=lambda a: (a["kind"], a["field_key"], a["source_text"]))})
        return out

    def normal(self, row):
        # columns and aliases carry no order (a column is found by its heading), so both sides sort the same way
        return {**row, "columns": sorted(row["columns"], key=lambda c: (c["target"], c["heading"])),
                "aliases": sorted(row["aliases"], key=lambda a: (a["kind"], a["field_key"], a["source_text"]))}

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        m = upsert(ImportMapping, {"client": install_client(install), "name": row["name"]},
                   {n: row[n] for n in NAMES})
        for c in row["columns"]:
            # a column is its heading (unique per mapping); several columns may share target `ignore`
            upsert(ImportColumn, {"mapping": m, "heading": c["heading"]}, {"target": c["target"]})
        for a in row["aliases"]:
            upsert(ImportAlias, {"mapping": m, "kind": a["kind"], "field_key": a["field_key"],
                                 "source_text": a["source_text"]}, {"target": a["target"]})
