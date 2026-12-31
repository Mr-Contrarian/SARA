"""Demo data generator (spec 11, brief 6). Fictional data only.

Uses core models and the modules' api.py only. Nothing imports this package.
"""
from __future__ import annotations

import json
import random
from datetime import date
from decimal import Decimal

from django.db import transaction

from sara.core.locations import scope_node
from sara.core.models import (
    Asset, AssetClass, AssetClassAlias, Client, ClientClassCode, Contract, Defect, Field, Frequency, Location, Manufacturer,
    ManufacturerAlias, Site, SeverityLevel, SeverityScale, ClassGroup, Technician, ValueList, ValueListGroup, ValueListItem,
)
from sara.modules.billing import api as billing_api
from sara.modules.class_library import api as class_api
from sara.modules.customer_reports import api as customer_reports_api
from sara.modules.pricing import api as pricing_api
from sara.modules.quotes import api as quotes_api
from sara.modules.register_import import api as register_import_api
from sara.modules.returns import api as returns_api
from sara.modules.rounds import api as rounds_api
from sara.modules.work_order_rules import api as rules_api

CLIENT_CODE = "DEMO"
CONTRACT_NUMBER = "DEMO-001"
FREQUENCIES = ["6M", "12M"]
SUBSYSTEMS = ["Intruder Detection", "Access Control", "CCTV"]
VARIANTS = ["Small", "Large"]
ASSETS_PER_SITE = 24
LIST_GROUP = "Demo"
LIST_KEY = "demo_cable_type"
CABLE_TYPES = ["Cat6", "Fibre", "Coax"]
CABLE_FIELD = "demo_cable_type"
BATTERY_FIELD = "demo_battery_date"
CAMERA_CLASS = "Demo Fixed Camera"
CAMERA_EXTRA_STEP = "Check the camera view against the site record"
DEMO_FIELD_KEYS = (CABLE_FIELD, BATTERY_FIELD)

# subsystem -> [(class name, requires_barcode, variant_required, base price)]
CLASSES = {
    "Intruder Detection": [("Demo PIR Detector", False, False, "18.50"), ("Demo Alarm Panel", True, True, "64.00")],
    "Access Control": [("Demo Card Reader", False, False, "22.00"), ("Demo Door Controller", True, True, "48.00")],
    "CCTV": [("Demo Fixed Camera", False, False, "26.00"), ("Demo Recorder", True, True, "72.00")],
}
# Stage 3b-3 (brief 3): two more subsystems, generated after everything above so seed 1 does not move.
EXTRA_SUBSYSTEMS = ["Fire", "Intercom"]
EXTRA_CLASSES = {
    "Fire": [("Demo Smoke Detector", False, False, "15.00"), ("Demo Fire Panel", True, True, "80.00")],
    "Intercom": [("Demo Intercom Station", False, False, "20.00"), ("Demo Intercom Master", True, True, "55.00")],
}
EXTRA_SUBSYSTEM_CODES = {"Fire": "SS-FIR", "Intercom": "SS-ICM"}
EXTRA_CLASS_CODES = {
    "Demo Smoke Detector": "AC-SMOK", "Demo Fire Panel": "AC-FIRE",
    "Demo Intercom Station": "AC-ICST", "Demo Intercom Master": "AC-ICMA",
}
EXTRA_WO = {"Fire": "FIR", "Intercom": "ICM"}
# Stage 4a2 (brief 7): a second contract of the same client at DEMO-S1, generated last with its own random stream.
SECOND_CONTRACT_NUMBER = "DEMO-ELE"
SECOND_GROUP = "Emergency Lighting"
SECOND_GROUP_CODE = "SS-EML"
SECOND_CLASSES = [("Demo Exit Sign", "AC-EXIT", "14.00"), ("Demo Emergency Luminaire", "AC-EMLU", "16.00")]
SECOND_ASSETS = 6
SECOND_SCALE_PRESET = "Critical / Safety /"
# site -> [(container class, class inside it, how many inside, index into the site's locations)]
EXTRA_ASSETS = {
    "DEMO-S1": [("Demo Fire Panel", "Demo Smoke Detector", 5, 0)],
    "DEMO-S2": [("Demo Fire Panel", "Demo Smoke Detector", 3, 0), ("Demo Intercom Master", "Demo Intercom Station", 3, 1)],
}
# site -> subsystem -> frequencies with a rule over the whole site. DEMO-S1 has no Intercom assets.
EXTRA_RULES = {"DEMO-S1": {"Fire": ["6M", "12M"], "Intercom": ["12M"]},
               "DEMO-S2": {"Fire": ["6M", "12M"], "Intercom": ["6M", "12M"]}}
TASKS = {
    "6M": ["Visual check of the device", "Functional test", "Record the result"],
    "12M": ["Visual check of the device", "Functional test", "Clean and inspect fixings", "Record the result"],
}
SITES = [
    ("DEMO-S1", "Demo Harbour Centre", {"Block A": ["Ground", "Level 1"], "Block B": ["Ground"]}),
    ("DEMO-S2", "Demo Riverside Campus", {"Admin": ["Ground"], "Workshop": ["Ground", "Mezzanine"]}),
]


def demo_exists() -> bool:
    return Client.objects.filter(code=CLIENT_CODE).exists()


@transaction.atomic
def reset() -> None:
    """Remove the demo client and everything under it, and the demo's classes and people."""
    # Nothing cascades into evidence (spec 5), so the demo's records go child-first.
    contracts = list(Contract.objects.filter(client__code=CLIENT_CODE))
    for contract in contracts:
        quotes_api.delete_contract_quotes(contract.pk)
    for site in list(Site.objects.filter(client__code=CLIENT_CODE)):
        register_import_api.delete_site_runs(site.pk)  # ImportRun.site and .mapping are PROTECT
        billing_api.delete_site_lines(site.pk)
        returns_api.delete_site_results(site.pk)
        Defect.objects.filter(round__site=site).delete()
        Defect.objects.filter(asset__site=site).delete()
        Defect.objects.filter(location__site=site).delete()
        rounds_api.delete_site_rounds(site.pk)
        rules_api.delete_site_rules(site.pk)
        class_api.delete_site_task_lists(site.pk)
        Asset.objects.filter(site=site).delete()
        Location.objects.filter(site=site).delete()
        site.delete()
    for contract in contracts:
        contract.delete()
    for client_id in Client.objects.filter(code=CLIENT_CODE).values_list("pk", flat=True):
        customer_reports_api.delete_client_templates(client_id)  # templates protect their client
    Client.objects.filter(code=CLIENT_CODE).delete()
    # Fields protect their value list, and the list protects its group.
    Field.objects.filter(key__in=DEMO_FIELD_KEYS).delete()
    ValueList.objects.filter(key=LIST_KEY).delete()
    ValueListGroup.objects.filter(name=LIST_GROUP, lists__isnull=True).delete()
    AssetClass.objects.filter(name__startswith="Demo ").delete()
    ClassGroup.objects.filter(name=SECOND_GROUP, parent__isnull=True).delete()
    Technician.objects.filter(initials__startswith="DT").delete()
    Manufacturer.objects.filter(name__startswith="Demo ").delete()
    # Labour tables belong to the pricing module; removed through its api.
    pricing_api.delete_labour_class("Demo Service")


def _assign_parents(site) -> None:
    """Every non-container asset goes in the container at its own location with the lowest barcode."""
    assets = list(Asset.objects.filter(site=site, status=Asset.Status.ACTIVE).select_related("asset_class"))
    containers: dict[int, list] = {}
    for a in assets:
        if a.asset_class.container:
            containers.setdefault(a.location_id, []).append(a)
    for a in assets:
        if a.asset_class.container or a.location_id not in containers:
            continue
        a.parent = min(containers[a.location_id], key=lambda c: str(c.value("barcode")))
        a.full_clean()
        a.save()


@transaction.atomic
def generate(seed: int) -> dict:
    """Create the demo data. Returns {"created": bool}; a re-run with the demo present changes nothing."""
    if demo_exists():
        return {"created": False}
    rng = random.Random(seed)
    freq = {f.code: f for f in Frequency.objects.filter(code__in=FREQUENCIES)}
    client = Client.objects.create(code=CLIENT_CODE, name="Demo Example Client", notes="Fictional demo data.")
    contract = Contract.objects.create(
        client=client, name="Demo Maintenance Contract", number=CONTRACT_NUMBER,
        start_date=date(2026, 1, 1), end_date=date(2028, 12, 31), status=Contract.Status.ACTIVE,
        parts_markup_pct=Decimal("15.00"),
    )
    manufacturer = Manufacturer.objects.create(name="Demo Makers")
    ManufacturerAlias.objects.create(manufacturer=manufacturer, alias="Demo Makers Pty")
    for initials, name in (("DT1", "Demo Technician One"), ("DT2", "Demo Technician Two")):
        Technician.objects.create(initials=initials, name=name)

    classes = {}
    for sub_name in SUBSYSTEMS:
        sub = ClassGroup.objects.get(name=sub_name, parent__isnull=True)
        for name, barcode, variant_req, _ in CLASSES[sub_name]:
            classes[name] = AssetClass.objects.create(
                group=sub, name=name,
                requires_barcode=barcode, rate_variant_required=variant_req,
                container=barcode,  # the three barcode classes are the containers
            )
            AssetClassAlias.objects.create(asset_class=classes[name], alias=name.replace("Demo ", ""))
    group = ValueListGroup.objects.get_or_create(name=LIST_GROUP)[0]
    cable_list = ValueList.objects.create(group=group, key=LIST_KEY, name="Demo cable type")
    for order, item in enumerate(CABLE_TYPES, start=1):
        ValueListItem.objects.create(value_list=cable_list, value=item, order=order)
    cable = Field.objects.create(
        key=CABLE_FIELD, label="Cable type", type=Field.Type.LIST, value_list=cable_list, order=100,
        audience=Field.Audience.CUSTOMER)
    cable.applies_to_groups.add(ClassGroup.objects.get(name="CCTV", parent__isnull=True))
    battery = Field.objects.create(
        key=BATTERY_FIELD, label="Battery date", type=Field.Type.DATE, order=101,
        audience=Field.Audience.CUSTOMER)
    battery.applies_to_groups.add(ClassGroup.objects.get(name="Intruder Detection", parent__isnull=True))
    for ac in classes.values():
        for code in FREQUENCIES:
            class_api.set_task_list(ac.pk, freq[code].pk, TASKS[code])

    sites = {}
    for code, name, buildings in SITES:
        site = Site.objects.create(
            client=client, code=code, name=name, address="1 Example Street", level4_name="")
        class_api.copy_presets_to_site(site.pk)  # the site's own lists, copied from the presets
        if code == "DEMO-S1":  # the one list that differs from its preset
            class_api.set_task_list(classes[CAMERA_CLASS].pk, freq["12M"].pk, TASKS["12M"] + [CAMERA_EXTRA_STEP], site_id=site.pk)
        sites[code] = (site, [
            Location.objects.create(site=site, level1=b, level2=lvl, level3="Main")
            for b, levels in buildings.items() for lvl in levels
        ])
    assets_by_site = {}
    for code, (site, locations) in sites.items():
        names = sorted(classes)
        for i in range(ASSETS_PER_SITE):
            ac = classes[names[(i + rng.randrange(len(names))) % len(names)]] if i >= len(names) else classes[names[i]]
            variant = VARIANTS[i % 2] if ac.rate_variant_required else ""
            values = {
                "description": f"{ac.name} {i + 1:02d}", "manufacturer": manufacturer.name,
                "model": f"DM-{rng.randrange(100, 999)}", "serial": f"DS{seed:03d}{code[-1]}{i + 1:04d}",
            }
            if ac.requires_barcode:
                values["barcode"] = f"DB{seed:03d}{code[-1]}{i + 1:04d}"
            if ac.group.name == "CCTV":
                values[CABLE_FIELD] = CABLE_TYPES[i % 3]
            if ac.group.name == "Intruder Detection" and not ac.container:
                values[BATTERY_FIELD] = f"2025-{i % 12 + 1:02d}-01"
            asset = Asset(
                site=site, location=locations[i % len(locations)], asset_class=ac,
                values=values, rate_variant=variant,
            )
            asset.full_clean()
            asset.save()
            if code == "DEMO-S1":
                asset.values["client_asset_id"] = f"CA-{asset.asset_ref}"
            if not ac.container:
                asset.values["date_installed"] = f"2024-{i % 12 + 1:02d}-15"
                asset.values["condition"] = str(i % 5 + 1)  # derived, not drawn: the random stream stays as it was
            if code == "DEMO-S1" or not ac.container:
                asset.full_clean()
                asset.save()
        _assign_parents(site)
        assets_by_site[code] = list(Asset.objects.filter(site=site))

    for sub_name in SUBSYSTEMS:
        ClientClassCode.objects.create(
            client=client, class_group=ClassGroup.objects.get(name=sub_name, parent__isnull=True),
            code=f"SS-{sub_name[:3].upper()}")
    for name, ac in classes.items():
        ClientClassCode.objects.create(client=client, asset_class=ac, code=f"AC-{_letters(name.removeprefix('Demo '))[:4].upper()}")

    used = {(a.asset_class_id, a.rate_variant) for items in assets_by_site.values() for a in items}
    for sub_name in SUBSYSTEMS:
        for name, _, _, price in CLASSES[sub_name]:
            ac = classes[name]
            for code in FREQUENCIES:
                for class_id, variant in sorted(used):
                    if class_id == ac.pk:
                        uplift = Decimal("0") if variant != "Large" else Decimal("12.00")
                        base = Decimal(price) * (Decimal("1") if code == "6M" else Decimal("1.5"))
                        pricing_api.set_rate_line(
                            contract_id=contract.pk, kind="service", asset_class_id=ac.pk,
                            frequency_id=freq[code].pk, variant=variant, unit_price=(base + uplift).quantize(Decimal("0.01")),
                        )
    for sub_name in SUBSYSTEMS:
        ac = classes[CLASSES[sub_name][0][0]]
        pricing_api.set_rate_line(
            contract_id=contract.pk, kind="remedial", asset_class_id=ac.pk, unit_price=Decimal("85.00"),
            description="Replace device",
        )

    for code, (site, _) in sites.items():
        for sub_name in SUBSYSTEMS:
            sub = ClassGroup.objects.get(name=sub_name, parent__isnull=True)
            for fcode in FREQUENCIES:
                common = dict(contract_id=contract.pk, site_id=site.pk, class_group_id=sub.pk,
                              frequency_id=freq[fcode].pk, valid_from=date(2026, 1, 1))
                wo = f"{code}-{sub_name[:3].upper()}-{fcode}"
                if code == "DEMO-S2" and sub_name == "CCTV" and fcode == "12M":
                    rules_api.upsert_rule(**common, client_wo="C-" + wo, contractor_wo="K-" + wo,
                                          billing_mode="fixed_per_round", fixed_amount=Decimal("950.00"))
                elif code == "DEMO-S1" and sub_name == "Intruder Detection" and fcode == "6M":
                    for building in ("Block A", "Block B"):
                        rules_api.upsert_rule(**common, scope_location_ids=[scope_node(site.pk, building).pk],
                                              client_wo=f"C-{wo}-{building[-1]}", contractor_wo=f"K-{wo}-{building[-1]}")
                else:
                    rules_api.upsert_rule(**common, client_wo="C-" + wo, contractor_wo="K-" + wo)

    preset = SeverityScale.objects.get(is_preset=True, name__startswith="Critical / Non-critical")
    scale = SeverityScale.objects.create(name="Demo severity scale", contract=contract, source_preset=preset)
    for level in preset.levels.all():
        SeverityLevel.objects.create(
            scale=scale, rank=level.rank, name=level.name, description=level.description,
            target_response_hours=level.target_response_hours, colour=level.colour,
        )

    senior = pricing_api.set_labour_role(class_name="Demo Service", role_name="Senior Technician",
                                         default_rate=Decimal("120.00"), min_charge_hours=Decimal("1.00"))
    pricing_api.set_labour_role(class_name="Demo Service", role_name="Technician",
                                default_rate=Decimal("95.00"), min_charge_hours=Decimal("1.00"))
    pricing_api.set_contract_labour_rate(contract_id=contract.pk, role_id=senior, rate_override=Decimal("130.00"))
    # Stage 3b-3: Fire and Intercom come last, from their own generator, so nothing above moves.
    _generate_extra_subsystems(seed, contract, client, manufacturer, sites, freq)
    _generate_second_contract(seed, client, manufacturer, sites, freq)
    return {"created": True}


def _generate_second_contract(seed, client, manufacturer, sites, freq) -> None:
    """Stage 4a2 brief 7.1: Emergency Lighting and its own contract at DEMO-S1; nothing at DEMO-S2."""
    rng = random.Random(seed + 4002)
    group = ClassGroup.objects.create(name=SECOND_GROUP)
    classes = []
    for name, code, price in SECOND_CLASSES:
        ac = AssetClass.objects.create(group=group, name=name)
        AssetClassAlias.objects.create(asset_class=ac, alias=name.replace("Demo ", ""))
        for fcode in FREQUENCIES:
            class_api.set_task_list(ac.pk, freq[fcode].pk, TASKS[fcode])
        classes.append((ac, code, Decimal(price)))
    ClientClassCode.objects.create(client=client, class_group=group, code=SECOND_GROUP_CODE)
    for ac, code, _ in classes:
        ClientClassCode.objects.create(client=client, asset_class=ac, code=code)
    site, locations = sites["DEMO-S1"]
    class_api.copy_presets_to_site(site.pk)
    for i in range(SECOND_ASSETS):
        ac = classes[i % 2][0]
        values = {"description": f"{ac.name} {i + 1:02d}", "manufacturer": manufacturer.name,
                  "model": f"DM-{rng.randrange(100, 999)}", "serial": f"DS{seed:03d}1E{i + 1:04d}"}
        asset = Asset(site=site, location=locations[i % len(locations)], asset_class=ac, values=values)
        asset.full_clean()
        asset.save()
        asset.values["client_asset_id"] = f"CA-{asset.asset_ref}"
        asset.values["date_installed"] = f"2024-{i % 12 + 1:02d}-15"
        asset.full_clean()
        asset.save()
    contract = Contract.objects.create(
        client=client, name="Demo Electrical Services", number=SECOND_CONTRACT_NUMBER,
        start_date=date(2026, 1, 1), end_date=date(2028, 12, 31), status=Contract.Status.ACTIVE,
        gst_setting=Contract.Gst.EXCLUSIVE)
    preset = SeverityScale.objects.get(is_preset=True, name__startswith=SECOND_SCALE_PRESET)
    scale = SeverityScale.objects.create(name="Demo electrical severity scale", contract=contract, source_preset=preset)
    for level in preset.levels.all():
        SeverityLevel.objects.create(
            scale=scale, rank=level.rank, name=level.name, description=level.description,
            target_response_hours=level.target_response_hours, colour=level.colour)
    for ac, _, price in classes:
        for fcode in FREQUENCIES:
            base = price * (Decimal("1") if fcode == "6M" else Decimal("1.5"))
            pricing_api.set_rate_line(
                contract_id=contract.pk, kind="service", asset_class_id=ac.pk, frequency_id=freq[fcode].pk,
                variant="", unit_price=base.quantize(Decimal("0.01")))
    rules_api.upsert_rule(
        contract_id=contract.pk, site_id=site.pk, class_group_id=group.pk, frequency_id=freq["6M"].pk,
        valid_from=date(2026, 1, 1), client_wo="ELE-6M", contractor_wo="K-ELE-6M")


def _generate_extra_subsystems(seed, contract, client, manufacturer, sites, freq) -> None:
    rng = random.Random(seed + 1000)
    classes = {}
    for sub_name in EXTRA_SUBSYSTEMS:
        sub = ClassGroup.objects.get(name=sub_name, parent__isnull=True)
        for name, barcode, variant_req, _ in EXTRA_CLASSES[sub_name]:
            classes[name] = AssetClass.objects.create(
                group=sub, name=name, requires_barcode=barcode, rate_variant_required=variant_req, container=barcode)
            AssetClassAlias.objects.create(asset_class=classes[name], alias=name.replace("Demo ", ""))
            for code in FREQUENCIES:
                class_api.set_task_list(classes[name].pk, freq[code].pk, TASKS[code])
    for site, _ in sites.values():
        class_api.copy_presets_to_site(site.pk)  # the new classes' lists; existing site lists stay

    def make(site, location, class_name, i, parent=None):
        ac = classes[class_name]
        values = {
            "description": f"{ac.name} {i + 1:02d}", "manufacturer": manufacturer.name,
            "model": f"DM-{rng.randrange(100, 999)}", "serial": f"DS{seed:03d}{site.code[-1]}{i + 1:04d}",
        }
        if ac.requires_barcode:
            values["barcode"] = f"DB{seed:03d}{site.code[-1]}{i + 1:04d}"
        variant = VARIANTS[i % 2] if ac.rate_variant_required else ""
        asset = Asset(site=site, location=location, asset_class=ac, values=values, rate_variant=variant, parent=parent)
        asset.full_clean()
        asset.save()
        if site.code == "DEMO-S1":
            asset.values["client_asset_id"] = f"CA-{asset.asset_ref}"
        if not ac.container:
            asset.values["date_installed"] = f"2024-{i % 12 + 1:02d}-15"
        if site.code == "DEMO-S1" or not ac.container:
            asset.full_clean()
            asset.save()
        return asset

    for code, groups in EXTRA_ASSETS.items():
        site, locations = sites[code]
        i = ASSETS_PER_SITE
        for container_class, child_class, count, where in groups:
            location = locations[where]
            panel = make(site, location, container_class, i)
            i += 1
            for _ in range(count):
                make(site, location, child_class, i, parent=panel)
                i += 1

    for sub_name in EXTRA_SUBSYSTEMS:
        ClientClassCode.objects.create(
            client=client, class_group=ClassGroup.objects.get(name=sub_name, parent__isnull=True),
            code=EXTRA_SUBSYSTEM_CODES[sub_name])
        for name, *_ in EXTRA_CLASSES[sub_name]:
            ClientClassCode.objects.create(client=client, asset_class=classes[name], code=EXTRA_CLASS_CODES[name])
        for name, _, variant_req, price in EXTRA_CLASSES[sub_name]:
            for fcode in FREQUENCIES:
                for variant in (VARIANTS if variant_req else [""]):
                    uplift = Decimal("12.00") if variant == "Large" else Decimal("0")
                    base = Decimal(price) * (Decimal("1") if fcode == "6M" else Decimal("1.5"))
                    pricing_api.set_rate_line(
                        contract_id=contract.pk, kind="service", asset_class_id=classes[name].pk,
                        frequency_id=freq[fcode].pk, variant=variant, unit_price=(base + uplift).quantize(Decimal("0.01")))

    for code, (site, _) in sites.items():
        for sub_name in EXTRA_SUBSYSTEMS:
            sub = ClassGroup.objects.get(name=sub_name, parent__isnull=True)
            for fcode in EXTRA_RULES[code][sub_name]:
                wo = f"{code}-{EXTRA_WO[sub_name]}-{fcode}"
                rules_api.upsert_rule(
                    contract_id=contract.pk, site_id=site.pk, class_group_id=sub.pk, frequency_id=freq[fcode].pk,
                    valid_from=date(2026, 1, 1), client_wo="C-" + wo, contractor_wo="K-" + wo)


def dump() -> dict:
    """The demo data with natural keys only: no ids, no timestamps. Asset refs are renumbered
    1..n in creation order so the dump is the same on any database (decision DP-S1-a)."""
    contract = Contract.objects.filter(client__code=CLIENT_CODE, number=CONTRACT_NUMBER).select_related("client").first()
    if contract is None:
        return {}
    freq_code = dict(Frequency.objects.values_list("id", "code"))
    sub_name = dict(ClassGroup.objects.values_list("id", "name"))
    site_code = dict(contract.client.sites.values_list("id", "code"))
    class_name = dict(AssetClass.objects.values_list("id", "name"))
    nodes = Location.objects.in_bulk()

    assets = list(Asset.objects.filter(site__client=contract.client).select_related(
        "site", "location", "asset_class").order_by("asset_ref"))
    ref = {a.asset_ref: "A%06d" % n for n, a in enumerate(assets, start=1)}
    out = {
        "client": {"code": contract.client.code, "name": contract.client.name},
        "contract": {
            "number": contract.number, "name": contract.name, "status": contract.status,
            "start_date": str(contract.start_date), "end_date": str(contract.end_date),
            "parts_markup_pct": str(contract.parts_markup_pct), "gst_setting": contract.gst_setting,
            "multi_frequency_rule": contract.multi_frequency_rule, "require_client_ref": contract.require_client_ref,
        },
        "sites": [
            {"code": s.code, "name": s.name, "level_names": list(s.level_names())}
            for s in contract.client.sites.order_by("code")
        ],
        "value_lists": [
            {"key": v.key, "name": v.name, "group": v.group.name, "items": v.current_items()}
            for v in ValueList.objects.filter(key=LIST_KEY).select_related("group")
        ],
        "fields": [
            {"key": f.key, "label": f.label, "type": f.type, "order": f.order,
             "value_list": f.value_list.key if f.value_list else None,
             "applies_to_groups": sorted(f.applies_to_groups.values_list("name", flat=True))}
            for f in Field.objects.filter(key__in=DEMO_FIELD_KEYS).order_by("order")
        ],
        "locations": [
            {"site": l.site.code, "building": l.level1, "level": l.level2, "area": l.level3}
            for l in Location.objects.filter(site__client=contract.client).select_related("site")
        ],
        "classes": [
            {"name": c.name, "subsystem": c.subsystem.name, "requires_barcode": c.requires_barcode,
             "rate_variant_required": c.rate_variant_required, "container": c.container,
             "aliases": c.alias_list}
            for c in AssetClass.objects.filter(name__startswith="Demo ").select_related("group")
        ],
        "assets": [
            {"asset_ref": ref[a.asset_ref], "site": a.site.code, "building": a.location.level1,
             "level": a.location.level2, "class": a.asset_class.name, "description": a.value("description"),
             "model": a.value("model"), "serial": a.value("serial"), "barcode": a.value("barcode"),
             "rate_variant": a.rate_variant,
             "client_asset_id": str(a.value("client_asset_id")).replace(a.asset_ref, ref[a.asset_ref]),
             "date_installed": (a.values or {}).get("date_installed"),
             "cable_type": (a.values or {}).get(CABLE_FIELD),
             "battery_date": (a.values or {}).get(BATTERY_FIELD),
             "parent_barcode": a.parent.value("barcode") if a.parent_id else None,
             "status": a.status}
            for a in assets
        ],
        "task_lists": [
            {"class": class_name[t["asset_class_id"]], "frequency": freq_code[t["frequency_id"]], "tasks": t["tasks"]}
            for t in class_api.list_task_lists(list(AssetClass.objects.filter(name__startswith="Demo ").values_list("id", flat=True)))
        ],
        "site_task_lists": [
            {"site": site_code[t["site_id"]], "class": class_name[t["asset_class_id"]],
             "frequency": freq_code[t["frequency_id"]], "tasks": t["tasks"]}
            for t in _site_task_lists(contract, class_name)
        ],
        "client_class_codes": [
            {"group": c.class_group.name if c.class_group_id else None,
             "class": c.asset_class.name if c.asset_class_id else None, "code": c.code}
            for c in contract.client.class_codes.select_related("class_group", "asset_class")
        ],
        "rate_lines": [
            {"kind": r["kind"], "class": class_name[r["asset_class_id"]],
             "frequency": freq_code.get(r["frequency_id"]), "variant": r["variant"],
             "unit_price": str(r["unit_price"]), "description": r["description"]}
            for r in pricing_api.list_rate_lines(contract.pk)
        ],
        "work_order_rules": [
            {"site": site_code[r["site_id"]], "subsystem": sub_name[r["class_group_id"]],
             "frequency": freq_code[r["frequency_id"]], "scope_buildings": sorted(nodes[i].level1 for i in r["scope_location_ids"]),
             "scope_level": "".join(nodes[i].level2 for i in r["scope_location_ids"]) if len(r["scope_location_ids"]) == 1 else "", "client_wo": r["client_wo"], "contractor_wo": r["contractor_wo"],
             "valid_from": str(r["valid_from"]), "valid_to": None if r["valid_to"] is None else str(r["valid_to"]),
             "billable": r["billable"], "billing_mode": r["billing_mode"],
             "fixed_amount": None if r["fixed_amount"] is None else str(r["fixed_amount"])}
            for r in rules_api.list_rules(contract.pk)
        ],
        "severity_scale": {
            "name": contract.severity_scale.name, "source_preset": contract.severity_scale.source_preset.name,
            "levels": [{"rank": l.rank, "name": l.name, "target_response_hours": l.target_response_hours,
                        "colour": l.colour} for l in contract.severity_scale.levels.all()],
        },
        "labour": _labour(contract.pk),
        "technicians": [{"initials": t.initials, "name": t.name} for t in Technician.objects.filter(initials__startswith="DT")],
    }
    out["other_contracts"] = [
        {"number": c.number, "name": c.name, "status": c.status, "gst_setting": c.gst_setting,
         "rate_lines": [
             {"kind": r["kind"], "class": class_name[r["asset_class_id"]],
              "frequency": freq_code.get(r["frequency_id"]), "variant": r["variant"],
              "unit_price": str(r["unit_price"]), "description": r["description"]}
             for r in pricing_api.list_rate_lines(c.pk)],
         "work_order_rules": [
             {"site": site_code[r["site_id"]], "subsystem": sub_name[r["class_group_id"]],
              "frequency": freq_code[r["frequency_id"]], "client_wo": r["client_wo"],
              "contractor_wo": r["contractor_wo"], "billable": r["billable"], "billing_mode": r["billing_mode"]}
             for r in rules_api.list_rules(c.pk)],
         "severity_scale": {
             "name": c.severity_scale.name, "source_preset": c.severity_scale.source_preset.name,
             "levels": [{"rank": l.rank, "name": l.name} for l in c.severity_scale.levels.all()]}}
        for c in Contract.objects.filter(client=contract.client).exclude(pk=contract.pk).order_by("number")]
    labour_roles = [r for r in out["labour"]["roles"] if r["class"].startswith("Demo ")]
    out["labour"]["roles"] = labour_roles
    for key in ("locations", "task_lists", "site_task_lists", "client_class_codes", "rate_lines", "work_order_rules"):
        out[key].sort(key=lambda row: json.dumps(row, sort_keys=True))
    return out


def _letters(text: str) -> str:
    return "".join(ch for ch in text if ch.isalpha())


def _site_task_lists(contract, class_name) -> list[dict]:
    out = []
    for site in contract.client.sites.order_by("code"):
        for t in class_api.list_task_lists(list(class_name), site_id=site.pk):
            if t["source"] == "site":
                out.append({**t, "site_id": site.pk})
    return out


def _labour(contract_id: int) -> dict:
    raw = pricing_api.list_labour(contract_id)
    return json.loads(json.dumps(raw, default=str))


def dump_json() -> str:
    return json.dumps(dump(), sort_keys=True, indent=2, default=str) + "\n"
