"""Client layer sections core owns (stage 4d brief 3): the client, its class codes, sites, locations, technicians and
contracts (with their defect category list and severity scale). Never the site's next-ref counter.
"""
from .models import (ClientClassCode, Contract, Location, Site, SeverityLevel, SeverityScale, Technician,
                     ValueList)
from .package_keys import (SEP, assign, class_path, contract_key, find_class, find_client, find_group, find_site,
                           find_value_list, group_paths, install_client, plain, scope_client, scope_code)
from .packages import CLIENT, PackageError, Provider, save_model

DEFS = ("class_tree", "frequencies", "value_lists", "severity_presets")
CLIENT_FIELDS = ("name", "notes", "active")
SITE_FIELDS = ("name", "address", "access_notes", "level1_name", "level2_name", "level3_name", "level4_name",
               "ref_prefix", "capture_blank_levels")
CODE_FIELDS = ("code", "barcode_required", "make_required", "model_required", "serial_required", "is_group")
CONTRACT_FIELDS = ("name", "number", "start_date", "end_date", "status", "parts_markup_pct", "markup_on_hire",
                   "gst_setting", "multi_frequency_rule", "require_client_ref")
LEVELS = ("level1", "level2", "level3", "level4")


class Clients(Provider):
    key, layer, label = "clients", CLIENT, "Client"
    description = "The client: code, name and notes."

    def export(self, scope=None):
        c = scope_client(scope)
        return [{"code": c.code, **plain(c, CLIENT_FIELDS)}] if c else []

    def row_key(self, row):
        return row["code"]

    def write(self, row, existing, install):
        from .models import Client

        obj = Client.objects.filter(code=row["code"]).first() or Client(code=row["code"])
        assign(obj, row, CLIENT_FIELDS)
        save_model(obj)


class ClientClassCodes(Provider):
    key, layer, label = "client_class_codes", CLIENT, "Client class codes"
    description = "The client's own codes for groups and classes, with required-field flags."
    depends = ("clients", "class_tree")

    def export(self, scope=None):
        c = scope_client(scope)
        if not c:
            return []
        paths = group_paths()
        out = []
        for cc in ClientClassCode.objects.filter(client=c).select_related("asset_class", "class_group"):
            target = ({"group": paths[cc.class_group_id]} if cc.class_group_id
                      else {"class": class_path(cc.asset_class, paths)})
            out.append({**target, **plain(cc, CODE_FIELDS)})
        return sorted(out, key=lambda r: (r.get("group", ""), r.get("class", "")))

    def row_key(self, row):
        return f"group: {row['group']}" if "group" in row else f"class: {row['class']}"

    def write(self, row, existing, install):
        client = install_client(install)
        group = find_group(row["group"]) if "group" in row else None
        asset_class = find_class(row["class"]) if "class" in row else None
        obj = ClientClassCode.objects.filter(client=client, class_group=group, asset_class=asset_class).first() \
            or ClientClassCode(client=client, class_group=group, asset_class=asset_class)
        assign(obj, row, CODE_FIELDS)
        save_model(obj)


class Sites(Provider):
    key, layer, label = "sites", CLIENT, "Sites"
    description = "Sites with level names and asset ref prefix (not the next number)."
    depends = ("clients",)

    def export(self, scope=None):
        c = scope_client(scope)
        if not c:
            return []
        return [{"code": s.code, **plain(s, SITE_FIELDS)} for s in Site.objects.filter(client=c).order_by("code")]

    def row_key(self, row):
        return row["code"]

    def write(self, row, existing, install):
        client = install_client(install)
        obj = Site.objects.filter(client=client, code=row["code"]).first() or Site(client=client, code=row["code"])
        assign(obj, row, SITE_FIELDS)  # a new site keeps the model's own next ref (the prefix's 1)
        save_model(obj)


class Locations(Provider):
    key, layer, label = "locations", CLIENT, "Locations"
    description = "The four location levels of each site."
    depends = ("sites",)

    def export(self, scope=None):
        c = scope_client(scope)
        if not c:
            return []
        rows = [{"site": loc.site.code, **{lv: getattr(loc, lv) for lv in LEVELS}}
                for loc in Location.objects.filter(site__client=c).select_related("site")]
        return sorted(rows, key=lambda r: (r["site"], *(r[lv] for lv in LEVELS)))

    def row_key(self, row):
        return row["site"] + SEP + " | ".join(row[lv] for lv in LEVELS)

    def row_label(self, row):
        return row["site"] + SEP + SEP.join(row[lv] for lv in LEVELS if row[lv])

    def write(self, row, existing, install):
        site = find_site(install_client(install), row["site"])
        levels = {lv: row[lv] for lv in LEVELS}
        if Location.objects.filter(site=site, **levels).exists():
            return
        save_model(Location(site=site, **levels))


class Technicians(Provider):
    key, layer, label = "technicians", CLIENT, "Technicians"
    description = "Technician initials and names (the install's whole list)."

    def export(self, scope=None):
        return [{"initials": t.initials, "name": t.name} for t in Technician.objects.order_by("initials")]

    def row_key(self, row):
        return row["initials"]

    def write(self, row, existing, install):
        obj = Technician.objects.filter(initials=row["initials"]).first() or Technician(initials=row["initials"])
        obj.name = row["name"]
        save_model(obj)


def scale_of(contract):
    scale = SeverityScale.objects.filter(contract=contract).first()
    if scale is None:
        return None
    levels = [{"rank": lv.rank, "name": lv.name, "description": lv.description,
               "target_response_hours": lv.target_response_hours, "colour": lv.colour}
              for lv in scale.levels.order_by("rank")]
    return {"name": scale.name, "source_preset": scale.source_preset.name if scale.source_preset_id else None,
            "levels": levels}


class Contracts(Provider):
    key, layer, label = "contracts", CLIENT, "Contracts"
    description = "Contracts with their defect category list (by key) and severity scale."
    depends = ("clients", "value_lists", "severity_presets")

    def export(self, scope=None):
        c = scope_client(scope)
        if not c:
            return []
        out = []
        for k in Contract.objects.filter(client=c).select_related("defect_category_list"):
            out.append({"key": contract_key(k), **plain(k, CONTRACT_FIELDS),
                        "defect_category_list": k.defect_category_list.key if k.defect_category_list_id else None,
                        "severity_scale": scale_of(k)})
        return sorted(out, key=lambda r: r["key"])

    def row_key(self, row):
        return row["key"]

    def write(self, row, existing, install):
        client = install_client(install)
        obj = next((k for k in Contract.objects.filter(client=client) if contract_key(k) == row["key"]), None) \
            or Contract(client=client)
        assign(obj, row, CONTRACT_FIELDS)
        obj.defect_category_list = find_value_list(row["defect_category_list"]) if row["defect_category_list"] else None
        save_model(obj)
        scale = row["severity_scale"]
        if scale is None:
            return
        mine = SeverityScale.objects.filter(contract=obj).first() or SeverityScale(contract=obj)
        mine.name = scale["name"]
        mine.source_preset = None
        if scale["source_preset"]:
            mine.source_preset = SeverityScale.objects.filter(is_preset=True, name=scale["source_preset"]).first()
            if mine.source_preset is None:
                raise PackageError(f"The severity scale preset '{scale['source_preset']}' is not in this install.")
        save_model(mine)
        have = {lv.rank: lv for lv in mine.levels.all()}
        for lv in scale["levels"]:
            level = have.get(lv["rank"]) or SeverityLevel(scale=mine, rank=lv["rank"])
            for f in ("name", "description", "target_response_hours", "colour"):
                setattr(level, f, lv[f])
            save_model(level)


_ = (find_client, scope_code, ValueList)  # re-exported for the module providers
