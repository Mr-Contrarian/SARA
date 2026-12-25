import io
import json
from collections import Counter
from pathlib import Path

import pytest
from django.core.management import call_command

from sara.core.models import Asset, AuditEntry, Client, Contract
from sara.modules.pricing.models import RateLine
from sara.modules.work_order_rules.models import WorkOrderRule

pytestmark = pytest.mark.django_db
GOLDEN = Path(__file__).resolve().parents[3] / "tests" / "golden" / "demo_seed1.json"


def run(*args):
    out = io.StringIO()
    call_command(*args, stdout=out)
    return out.getvalue()


def counts():
    return (Client.objects.count(), Asset.objects.count(), RateLine.objects.count(), WorkOrderRule.objects.count())


def test_demo_meets_brief_shape():
    run("sara_demo", "--seed", "1")
    contract = Contract.objects.get(client__code="DEMO")
    sites = list(contract.sites.all())
    assert len(sites) == 2
    for site in sites:
        assert site.locations.count() >= 3
        assert site.locations.values("building").distinct().count() >= 2
        assert site.assets.filter(status="active").count() >= 20
    refs = list(Asset.objects.values_list("asset_ref", flat=True))
    assert len(refs) == len(set(refs))
    classes = {a.asset_class for a in Asset.objects.all()}
    per_subsystem = Counter(c.subsystem.name for c in classes)
    assert len(per_subsystem) == 3 and min(per_subsystem.values()) >= 2
    assert any(c.rate_variant_required for c in classes)
    modes = {r.billing_mode for r in WorkOrderRule.objects.all()}
    assert modes == {"fixed_per_round", "per_asset"}
    assert any(r.scope_buildings for r in WorkOrderRule.objects.all())
    assert contract.severity_scale.source_preset.is_preset
    assert contract.labour_rates.count() == 1


def test_every_class_frequency_in_use_has_task_list_rate_and_rule():
    from sara.modules.class_library.models import TaskList

    run("sara_demo", "--seed", "1")
    contract = Contract.objects.get(client__code="DEMO")
    used = {(a.asset_class_id, a.rate_variant) for a in Asset.objects.all()}
    for code in ("6M", "12M"):
        for class_id, variant in used:
            assert RateLine.objects.filter(contract=contract, kind="service", asset_class_id=class_id,
                                           frequency__code=code, variant=variant).exists()
    for class_id in {c for c, _ in used}:
        assert TaskList.objects.filter(asset_class_id=class_id).count() == 2
    for site in contract.sites.all():
        for sub in {a.asset_class.subsystem for a in site.assets.all()}:
            for code in ("6M", "12M"):
                assert WorkOrderRule.objects.filter(site=site, subsystem=sub, frequency__code=code).exists()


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
