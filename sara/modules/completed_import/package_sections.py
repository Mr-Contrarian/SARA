"""Saved completed import mappings as a client layer package section (stage 4d brief 3)."""
from sara.core.package_keys import install_client, scope_client, upsert
from sara.core.packages import CLIENT, Provider

from .models import CompletedColumn, CompletedMapping, CompletedValueMap


class CompletedMappings(Provider):
    key, layer, label = "completed_import_mappings", CLIENT, "Completed import mappings"
    description = "The saved columns and value maps of the completed workbook import."
    depends = ("clients",)

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        out = []
        for m in CompletedMapping.objects.filter(client=client).order_by("name"):
            out.append({
                "name": m.name, "heading_row": m.heading_row,
                "columns": sorted(({"heading": c.heading, "target": c.target} for c in m.columns.all()),
                                  key=lambda c: (c["heading"], c["target"])),
                "value_maps": sorted(({"column_key": v.column_key, "source": v.source, "target": v.target}
                                      for v in m.value_maps.all()),
                                     key=lambda v: (v["column_key"], v["source"]))})
        return out

    def normal(self, row):
        return {**row, "columns": sorted(row["columns"], key=lambda c: (c["heading"], c["target"])),
                "value_maps": sorted(row["value_maps"], key=lambda v: (v["column_key"], v["source"]))}

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        m = upsert(CompletedMapping, {"client": install_client(install), "name": row["name"]},
                   {"heading_row": row["heading_row"]})
        for c in row["columns"]:
            upsert(CompletedColumn, {"mapping": m, "heading": c["heading"]}, {"target": c["target"]})
        for v in row["value_maps"]:
            upsert(CompletedValueMap, {"mapping": m, "column_key": v["column_key"], "source": v["source"]},
                   {"target": v["target"]})
