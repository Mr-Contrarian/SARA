"""Client layer sections: export scope, natural keys, round trip onto another install's rows, safety (stage 4d brief 3)."""
from decimal import Decimal

import pytest

from sara.core.models import Contract, Location, Site, Technician
from sara.core.packages import CLIENT, DEFINITIONS, PackageError
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.packages import engine
from sara.modules.packages import format as fmt
from sara.modules.pricing.models import RateLine
from sara.modules.register_import.models import ImportMapping
from tests.test_quote_builder import rate, world

pytestmark = pytest.mark.django_db

CLIENT_KEYS = ["clients", "client_class_codes", "sites", "locations", "technicians", "contracts", "rate_lines",
               "contract_labour_rates", "sheet_templates", "work_order_rules", "customer_templates",
               "register_import_mappings", "completed_import_mappings", "reference_import_mappings"]


def export(code, keys=None):
    return fmt.read(engine.build(keys or CLIENT_KEYS, name="c", layer=CLIENT, scope={"client": code}))


def walk(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k != "id" and not k.endswith("_id"), k
            walk(v)
    elif isinstance(obj, list):
        for v in obj:
            walk(v)


@pytest.fixture
def setup(db):
    contract, site, _ = world()
    rate(contract, "123.45")
    make_asset(site)
    Technician.objects.create(initials="ZZ", name="Zed")
    ImportMapping.objects.create(client=contract.client, name="Main")
    other = make_site(make_contract("OTHER"))
    return contract, site, other


def test_every_client_section_is_registered_and_client_layer():
    provs = engine.providers()
    for key in CLIENT_KEYS:
        assert provs[key].layer == CLIENT, key


def test_export_is_one_client_only_with_no_ids_and_no_site_counter(setup):
    contract, site, other = setup
    pkg = export(contract.client.code)
    walk(pkg.sections)
    assert [r["code"] for r in pkg.sections["clients"]] == [contract.client.code]
    assert [r["code"] for r in pkg.sections["sites"]] == [site.code]
    assert other.code not in str(pkg.sections)
    assert all("next_ref" not in r for r in pkg.sections["sites"])
    assert pkg.sections["rate_lines"][0]["unit_price"] == "123.45"
    assert "assets" not in pkg.sections


def test_the_definitions_a_client_section_needs_travel_with_it(setup):
    contract, _, _ = setup
    pkg = export(contract.client.code, ["rate_lines"])
    assert {"class_tree", "frequencies", "contracts", "clients"} <= set(pkg.sections)


def test_unknown_client_exports_empty_sections(setup):
    pkg = export("NOPE", ["sites"])
    assert pkg.sections["sites"] == []


def test_same_install_previews_all_same(setup):
    contract, _, _ = setup
    pkg = export(contract.client.code)
    for sec in engine.preview(pkg):
        assert sec["clash"] == 0, sec["key"]
        assert sec["new"] == 0, sec["key"]


def test_round_trip_adds_missing_rows_and_clash_choice_restores(setup):
    contract, site, _ = setup
    pkg = export(contract.client.code)
    RateLine.objects.filter(contract=contract).update(unit_price=Decimal("1.00"))
    prev = {s["key"]: s for s in engine.preview(pkg)}
    assert prev["rate_lines"]["clash"] == 1
    engine.apply(pkg, None, {})  # default: keep mine
    assert RateLine.objects.get(contract=contract).unit_price == Decimal("1.00")
    row = next(r for r in prev["rate_lines"]["rows"] if r["status"] == "clash")
    engine.apply(pkg, ["rate_lines"], {"rate_lines": {row["key"]: "file"}})
    assert RateLine.objects.get(contract=contract).unit_price == Decimal("123.45")


def test_apply_onto_an_install_without_the_client_builds_it(setup):
    contract, site, _ = setup
    code, site_code = contract.client.code, site.code
    pkg = export(code, ["sites", "contracts", "technicians"])
    Technician.objects.filter(initials="ZZ").delete()
    # an install with none of this client's sites and contracts
    from sara.core.models import Asset, Client

    Asset.objects.filter(site=site).delete()
    Location.objects.filter(site=site).delete()
    Contract.objects.filter(client__code=code).delete()
    Site.objects.filter(client__code=code).delete()
    Client.objects.filter(code=code).delete()
    engine.apply(pkg)
    assert Site.objects.filter(client__code=code, code=site_code).exists()
    assert Contract.objects.filter(client__code=code).count() == 1
    assert Technician.objects.filter(initials="ZZ").exists()


def test_definitions_package_refuses_client_sections():
    with pytest.raises(PackageError):
        engine.build(["sites"], name="x", layer=DEFINITIONS)


def test_no_asset_section_exists():
    assert not [k for k in engine.providers() if k.startswith(("asset", "round", "return", "defect", "quote"))]


def test_every_section_round_trips_after_its_rows_are_deleted(setup, settings, tmp_path):
    import datetime

    from sara.core.models import ClassGroup, Frequency
    from sara.modules.customer_reports.models import CustomerTemplate
    from sara.modules.customer_reports.tests.helpers import make_template
    from sara.modules.work_order_rules.models import WorkOrderRule

    settings.MEDIA_ROOT = tmp_path / "media"
    contract, site, _ = setup
    tpl = make_template(client=contract.client, name="Defects")
    loc = Location.objects.filter(site=site).first()
    rule = WorkOrderRule.objects.create(
        contract=contract, site=site, class_group=ClassGroup.objects.get(name="CCTV"),
        frequency=Frequency.objects.get(code="6M"), valid_from=datetime.date(2026, 2, 1), client_wo="WO1")
    rule.scope_locations.set([loc])
    code = contract.client.code
    before = export(code)
    walk(before.sections)
    RateLine.objects.all().delete()
    WorkOrderRule.objects.all().delete()
    ImportMapping.objects.all().delete()
    tpl.delete()
    assert not CustomerTemplate.objects.exists()
    engine.apply(before)
    after = export(code)
    for key, rows in before.sections.items():
        assert after.sections[key] == rows, key
    assert after.sections["work_order_rules"][0]["scope"] == [before.sections["work_order_rules"][0]["scope"][0]]
    assert set(after.files) == set(before.files) and before.files


def test_export_setup_button_on_the_clients_own_page_preselects_the_client(client):
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group

    from sara.core.tests.helpers import make_contract

    user = get_user_model().objects.create_user("exp_admin")
    user.groups.add(Group.objects.get(name="Admin"))
    client.force_login(user)
    contract = make_contract("EXP")
    pk = contract.client_id
    page = client.get(f"/contracts/clients/?panel={pk}").content.decode()
    link = "/packages/export-client/?client=EXP"
    assert f'href="{link}"' in page and "Export setup" in page
    assert "Export setup" not in client.get("/contracts/clients/?panel=new").content.decode()
    chooser = client.get(link).content.decode()
    assert '<option value="EXP" selected>' in chooser
    menu = client.get("/contracts/clients/").content.decode()
    assert "Export client setup" in menu  # the menu entry stays
