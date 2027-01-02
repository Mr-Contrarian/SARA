"""Customer templates (with their workbook) as a client layer package section (stage 4d brief 3). The workbook goes
under files/ named by its content hash, so the same file is stored once and a changed file shows as a clash."""
import hashlib

from django.core.files.base import ContentFile

from sara.core.package_keys import install_client, plain, scope_client, upsert
from sara.core.packages import CLIENT, PackageError, Provider, save_model

from .models import CustomerTemplate, TemplateColumn, TemplateHeaderCell, read_file

NAMES = ("kind", "sheet_name", "first_data_row", "active", "filter_source", "filter_values")
LAYOUT = ("layout_report", "is_default", "sort", "group_by", "offered_filters")  # a report layout has no workbook (4a8 A8)
LAYOUT_DEFAULTS = {"layout_report": "", "is_default": False, "sort": [], "group_by": "", "offered_filters": []}  # a package made before 4a8
JOIN = ("join_with", "skip_blanks", "remove_repeats", "parts")
HEADER = ("source_key", "fixed_text", "output_type", *JOIN)
COLUMN = ("source_key", "fixed_text", "value_map", "output_type", "path_include_site", "path_site_separator",
          "path_level_separator", "path_separator_2", "path_separator_3", "path_separator_4", "heading", *JOIN)
JOIN_DEFAULTS = {"join_with": None, "skip_blanks": True, "remove_repeats": True, "parts": None, "heading": ""}  # a package made before 4a7


def file_name(data):
    return hashlib.sha256(data).hexdigest()[:24] + ".xlsx"


class CustomerTemplates(Provider):
    key, layer, label = "customer_templates", CLIENT, "Customer templates"
    description = "The customer's own Excel files with their columns, header cells, value maps and row filters."
    depends = ("clients",)

    def _templates(self, scope):
        client = scope_client(scope)
        return CustomerTemplate.objects.filter(client=client) if client else CustomerTemplate.objects.none()

    def export(self, scope=None):
        out = []
        for t in self._templates(scope).order_by("name"):
            out.append({
                "name": t.name, **plain(t, NAMES), **plain(t, LAYOUT),
                "file": file_name(read_file(t.file)) if t.file else "",
                "header_cells": [{"cell": h.cell, **plain(h, HEADER)} for h in t.header_cells.order_by("cell")],
                "columns": [{"letter": c.letter, **plain(c, COLUMN)} for c in t.columns.order_by("letter")]})
        return out

    def export_files(self, scope=None):
        files = {}
        for t in self._templates(scope).exclude(file=""):
            data = read_file(t.file)
            files[file_name(data)] = data
        return files

    def row_key(self, row):
        return row["name"]

    def write(self, row, existing, install):
        client = install_client(install)
        layout = bool(row.get("layout_report"))
        data = (install.get("files") or {}).get(row["file"]) if row.get("file") else None
        if data is None and not layout:
            raise PackageError(f"The workbook '{row['file']}' is not in the file.")
        obj = CustomerTemplate.objects.filter(client=client, name=row["name"]).first() \
            or CustomerTemplate(client=client, name=row["name"])
        for name in NAMES:
            setattr(obj, name, row[name])
        for name in LAYOUT:
            setattr(obj, name, row.get(name, LAYOUT_DEFAULTS[name]))
        if not layout and (not obj.pk or file_name(read_file(obj.file)) != row["file"]):
            obj.file.save(f"{row['name']}.xlsx", ContentFile(data), save=False)
        save_model(obj, validate=False)  # save() validates the workbook itself
        for h in row["header_cells"]:
            upsert(TemplateHeaderCell, {"template": obj, "cell": h["cell"]}, {n: h.get(n, JOIN_DEFAULTS.get(n)) for n in HEADER})
        for c in row["columns"]:
            upsert(TemplateColumn, {"template": obj, "letter": c["letter"]},
                   {n: c.get(n, JOIN_DEFAULTS.get(n)) if n in JOIN_DEFAULTS else c[n] for n in COLUMN})
        save_model(obj, validate=False)
