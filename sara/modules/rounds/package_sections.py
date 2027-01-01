"""Sheet templates as a client layer package section (stage 4d brief 3)."""
from sara.core.models import Contract
from sara.core.package_keys import SEP, contract_key, find_contract, install_client, plain, scope_client, upsert
from sara.core.packages import CLIENT, Provider, save_model

from .models import SheetTemplate, TemplateField

FIELD_NAMES = ("label", "order", "hidden", "required", "read_only")


class SheetTemplates(Provider):
    key, layer, label = "sheet_templates", CLIENT, "Sheet templates"
    description = "Each contract's sheet templates with their columns."
    depends = ("contracts", "fields")

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        out = []
        for t in SheetTemplate.objects.filter(contract__client=client).select_related("contract"):
            cols = [{"key": f.key, **plain(f, FIELD_NAMES)} for f in t.fields.order_by("order", "key")]
            out.append({"contract": contract_key(t.contract), "name": t.name, "version": t.version,
                        "active": t.active, "columns": cols})
        return sorted(out, key=lambda r: self.row_key(r))

    def row_key(self, row):
        return f"{row['contract']}{SEP}{row['name']} v{row['version']}"

    def write(self, row, existing, install):
        contract = find_contract(install_client(install), row["contract"])
        assert isinstance(contract, Contract)
        # made inactive first: an active template must already show its locked columns
        template = upsert(SheetTemplate, {"contract": contract, "name": row["name"], "version": row["version"]}, {})
        for col in row["columns"]:
            upsert(TemplateField, {"template": template, "key": col["key"]}, {n: col[n] for n in FIELD_NAMES})
        if template.active != row["active"]:
            template.active = row["active"]
            save_model(template)
