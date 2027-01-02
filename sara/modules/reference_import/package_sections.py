"""Saved reference import choices as one client layer package section (stage 4d brief 3): task list import choices,
classification columns (rate card columns), rate card class and frequency choices, client asset ID import columns."""
from sara.core.package_keys import (class_path, find_class, find_frequency, group_paths, install_client, scope_client,
                                    upsert)
from sara.core.packages import CLIENT, PackageError, Provider

from .models import (AssetIdColumnMapping, RateClassMapping, RateColumnMapping, RateFrequencyMapping,
                     TaskFrequencyMapping, TaskImportMapping)


class ReferenceMappings(Provider):
    key, layer, label = "reference_import_mappings", CLIENT, "Reference import choices"
    description = "Saved task list, rate card and client asset ID import choices."
    depends = ("clients", "class_tree", "frequencies")

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        paths, out = group_paths(), []
        for m in TaskImportMapping.objects.filter(client=client).prefetch_related("classes"):
            out.append({"kind": "task_import", "subsystem": m.source_subsystem, "type": m.source_type,
                        "classes": sorted(class_path(c, paths) for c in m.classes.all())})
        for m in TaskFrequencyMapping.objects.filter(client=client).select_related("frequency"):
            out.append({"kind": "task_frequency", "text": m.source_text,
                        "frequency": m.frequency.code if m.frequency_id else ""})  # blank = leave the text out
        for m in RateColumnMapping.objects.filter(client=client):
            out.append({"kind": "rate_column", "target": m.target, "heading": m.heading})
        for m in RateClassMapping.objects.filter(client=client).select_related("asset_class"):
            out.append({"kind": "rate_class", "text": m.source_text, "class": class_path(m.asset_class, paths)})
        for m in RateFrequencyMapping.objects.filter(client=client).select_related("frequency"):
            out.append({"kind": "rate_frequency", "text": m.source_text, "frequency": m.frequency.code if m.frequency_id else ""})
        for m in AssetIdColumnMapping.objects.filter(client=client):
            out.append({"kind": "asset_id_column", "target": m.target, "heading": m.heading})
        return sorted(out, key=lambda r: self.row_key(r))

    def row_key(self, row):
        ident = row.get("text") or row.get("target") or f"{row.get('subsystem')} | {row.get('type')}"
        return f"{row['kind']}: {ident}"

    def write(self, row, existing, install):
        client, kind = install_client(install), row["kind"]
        if kind == "task_import":
            m = upsert(TaskImportMapping, {"client": client, "source_subsystem": row["subsystem"],
                                           "source_type": row["type"]}, {})
            m.classes.set([find_class(p) for p in row["classes"]])
        elif kind == "task_frequency":
            upsert(TaskFrequencyMapping, {"client": client, "source_text": row["text"]},
                   {"frequency": find_frequency(row["frequency"]) if row["frequency"] else None})
        elif kind == "rate_column":
            upsert(RateColumnMapping, {"client": client, "target": row["target"]}, {"heading": row["heading"]})
        elif kind == "rate_class":
            upsert(RateClassMapping, {"client": client, "source_text": row["text"]},
                   {"asset_class": find_class(row["class"])})
        elif kind == "rate_frequency":
            upsert(RateFrequencyMapping, {"client": client, "source_text": row["text"]},
                   {"frequency": find_frequency(row["frequency"])})
        elif kind == "asset_id_column":
            upsert(AssetIdColumnMapping, {"client": client, "target": row["target"]}, {"heading": row["heading"]})
        else:
            raise PackageError(f"Unknown choice kind '{kind}'.")
