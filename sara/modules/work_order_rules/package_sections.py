"""Work order rules as a client layer package section (stage 4d brief 3): site by code, group by path, scope by
location path."""
from sara.core.package_keys import (SEP, contract_key, find_contract, find_frequency, find_group, find_location,
                                    find_site, group_paths, install_client, location_path, plain, scope_client)
from sara.core.packages import CLIENT, PackageError, Provider, save_model

from .models import WorkOrderRule

NAMES = ("client_wo", "contractor_wo", "valid_from", "valid_to", "billable", "billing_mode", "fixed_amount")


class WorkOrderRules(Provider):
    key, layer, label = "work_order_rules", CLIENT, "Work order rules"
    description = "The rules that decide billable and which work order a round takes."
    depends = ("contracts", "sites", "locations", "class_tree", "frequencies")

    def export(self, scope=None):
        client = scope_client(scope)
        if not client:
            return []
        paths = group_paths()
        out = []
        for r in WorkOrderRule.objects.filter(contract__client=client).select_related(
                "contract", "site", "class_group", "frequency").prefetch_related("scope_locations"):
            out.append({"contract": contract_key(r.contract), "site": r.site.code, "group": paths[r.class_group_id],
                        "frequency": r.frequency.code,
                        "scope": sorted(location_path(loc) for loc in r.scope_locations.all()), **plain(r, NAMES)})
        return sorted(out, key=lambda r: self.row_key(r))

    def row_key(self, row):
        return SEP.join([row["site"], row["group"], row["frequency"], row["valid_from"], "+".join(row["scope"])])

    def write(self, row, existing, install):
        client = install_client(install)
        site = find_site(client, row["site"])
        group, freq = find_group(row["group"]), find_frequency(row["frequency"])
        locs = [find_location(site, p) for p in row["scope"]]
        lookup = {"site": site, "class_group": group, "frequency": freq, "valid_from": row["valid_from"]}
        obj = next((r for r in WorkOrderRule.objects.filter(**lookup)
                    if sorted(location_path(loc) for loc in r.scope_locations.all()) == row["scope"]), None)
        obj = obj or WorkOrderRule(**lookup)
        obj.contract = find_contract(client, row["contract"])
        for name in NAMES:
            field = obj._meta.get_field(name)
            value = row[name]
            setattr(obj, name, None if value is None and field.null else field.to_python(value))
        obj._pending_scope = locs
        try:
            save_model(obj)
        except PackageError:
            raise
        obj.scope_locations.set(locs)
