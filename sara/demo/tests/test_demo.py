import io
import json
from collections import Counter
from pathlib import Path

import pytest
from django.core.management import call_command

from sara.core.models import Asset, AuditEntry, Client, Contract, Frequency
from sara.modules.class_library import api as class_api
from sara.modules.pricing import api as pricing_api
from sara.modules.work_order_rules import api as rules_api

pytestmark = pytest.mark.django_db
GOLDEN = Path(__file__).resolve().parents[3] / "tests" / "golden" / "demo_seed1.json"


def run(*args):
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


def demo_contract():
    return Contract.objects.get(client__code="DEMO")


def counts():
    contract = Contract.objects.filter(client__code="DEMO").first()
    rate_lines = len(pricing_api.list_rate_lines(contract.pk)) if contract else 0
    rules = len(rules_api.list_rules(contract.pk)) if contract else 0
    return (Client.objects.count(), Asset.objects.count(), rate_lines, rules)


def test_demo_meets_brief_shape():
    run("sara_demo", "--seed", "1")
    contract = Contract.objects.get(client__code="DEMO")
    sites = list(contract.sites.all())
    assert len(sites) == 2
    for site in sites:
        assert site.locations.count() >= 3
        assert site.locations.values("level1").distinct().count() >= 2
        assert site.assets.filter(status="active").count() >= 20
    refs = list(Asset.objects.values_list("asset_ref", flat=True))
    assert len(refs) == len(set(refs))
    classes = {a.asset_class for a in Asset.objects.all()}
    per_subsystem = Counter(c.subsystem.name for c in classes)
    assert len(per_subsystem) == 3 and min(per_subsystem.values()) >= 2
    assert any(c.rate_variant_required for c in classes)
    rules = rules_api.list_rules(contract.pk)
    assert {r["billing_mode"] for r in rules} == {"fixed_per_round", "per_asset"}
    assert any(r["scope_location_ids"] for r in rules)
    assert contract.severity_scale.source_preset.is_preset
    assert contract.labour_rates.count() == 1


def test_every_class_frequency_in_use_has_task_list_rate_and_rule():
    run("sara_demo", "--seed", "1")
    contract = demo_contract()
    freq_ids = {f.code: f.pk for f in Frequency.objects.filter(code__in=("6M", "12M"))}
    used = {(a.asset_class_id, a.rate_variant) for a in Asset.objects.all()}
    rate_keys = {
        (r["asset_class_id"], r["frequency_id"], r["variant"])
        for r in pricing_api.list_rate_lines(contract.pk) if r["kind"] == "service"
    }
    for code in ("6M", "12M"):
        for class_id, variant in used:
            assert (class_id, freq_ids[code], variant) in rate_keys
    task_lists = class_api.list_task_lists([c for c, _ in used])
    for class_id in {c for c, _ in used}:
        assert len([t for t in task_lists if t["asset_class_id"] == class_id]) == 2
    rule_keys = {(r["site_id"], r["class_group_id"], r["frequency_id"]) for r in rules_api.list_rules(contract.pk)}
    for site in contract.sites.all():
        for sub in {a.asset_class.subsystem for a in site.assets.all()}:
            for code in ("6M", "12M"):
                assert (site.pk, sub.pk, freq_ids[code]) in rule_keys


def test_rerun_changes_nothing():
    run("sara_demo", "--seed", "1")
    before, audit = counts(), AuditEntry.objects.count()
    assert "nothing changed" in run("sara_demo", "--seed", "1")
    assert counts() == before and AuditEntry.objects.count() == audit


def test_reset_rebuilds_same_dump_with_fresh_refs():
    run("sara_demo", "--seed", "1")
    first, first_refs = run("sara_demo_dump"), set(Asset.objects.values_list("asset_ref", flat=True))
    run("sara_demo", "--seed", "1", "--reset")
    assert counts()[0] == 1
    assert run("sara_demo_dump") == first
    assert not first_refs & set(Asset.objects.values_list("asset_ref", flat=True))  # refs are never reused


def test_dump_has_no_ids_or_timestamps_and_is_sorted():
    run("sara_demo", "--seed", "1")
    text = run("sara_demo_dump")
    data = json.loads(text)
    assert text == json.dumps(data, sort_keys=True, indent=2) + "\n"
    assert '"id"' not in text and "created_at" not in text and "updated_at" not in text
    assert [a["asset_ref"] for a in data["assets"]][:2] == ["A000001", "A000002"]


def test_different_seed_gives_different_data():
    run("sara_demo", "--seed", "1")
    one = run("sara_demo_dump")
    run("sara_demo", "--seed", "2", "--reset")
    assert run("sara_demo_dump") != one


def test_empty_dump_without_demo():
    assert json.loads(run("sara_demo_dump")) == {}


def test_names_are_fictional_markers():
    run("sara_demo", "--seed", "1")
    data = json.loads(run("sara_demo_dump"))
    assert data["client"]["code"] == "DEMO" and data["client"]["name"].startswith("Demo")
    assert all(s["name"].startswith("Demo") for s in data["sites"])


def test_golden(update_golden):
    run("sara_demo", "--seed", "1")
    current = run("sara_demo_dump")
    if update_golden:
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(current, encoding="utf-8")
    assert GOLDEN.exists(), "golden file missing: run pytest --update-golden and tell Caleb"
    assert current == GOLDEN.read_text(encoding="utf-8")


def test_stage_3b1_demo_additions():
    from sara.core.models import AssetClass, ClientClassCode, Site

    run("sara_demo", "--seed", "1")
    contract = demo_contract()
    assert contract.multi_frequency_rule == Contract.MultiFrequencyRule.EACH
    s1, s2 = Site.objects.get(code="DEMO-S1"), Site.objects.get(code="DEMO-S2")
    cam, f12 = AssetClass.objects.get(name="Demo Fixed Camera"), Frequency.objects.get(code="12M")
    preset = class_api.get_task_list(cam.pk, f12.pk)
    assert class_api.get_task_list(cam.pk, f12.pk, site_id=s1.pk) == preset + ["Check the camera view against the site record"]
    assert class_api.get_task_list(cam.pk, f12.pk, site_id=s2.pk) == preset
    assert all(t["source"] == "site" for t in class_api.list_task_lists([cam.pk], site_id=s2.pk))
    s1_assets = list(Asset.objects.filter(site=s1))
    assert all(a.value("client_asset_id") == f"CA-{a.asset_ref}" for a in s1_assets)
    assert not any(a.value("client_asset_id") for a in Asset.objects.filter(site=s2))
    for a in Asset.objects.filter(asset_class__container=False):
        assert str(a.values["date_installed"]).startswith("2024-") and str(a.values["date_installed"]).endswith("-15")
    assert not any((a.values or {}).get("date_installed") for a in Asset.objects.filter(asset_class__container=True))
    codes = {(c.class_group.name if c.class_group_id else c.asset_class.name): c.code
             for c in ClientClassCode.objects.filter(client__code="DEMO")}
    assert codes["Intruder Detection"] == "SS-INT" and codes["CCTV"] == "SS-CCT" and codes["Access Control"] == "SS-ACC"
    assert codes["Demo Fixed Camera"] == "AC-FIXE" and codes["Demo PIR Detector"] == "AC-PIRD"  # letters only
    assert len(codes) == 9


def test_reset_removes_class_codes_and_site_lists():
    from sara.core.models import AssetClass, ClientClassCode, Site

    run("sara_demo", "--seed", "1")
    from sara.demo import generator

    generator.reset()
    assert not ClientClassCode.objects.exists()
    assert not Site.objects.filter(code__startswith="DEMO").exists()
    assert not AssetClass.objects.filter(name__startswith="Demo ").exists()  # their lists went first or the delete would be refused
