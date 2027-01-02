"""Stage 4d brief 4.3 and 4.4: the accept round trips (definitions, then one client's setup) through the engine."""
import datetime

import pytest

from sara.core.models import (AssetClass, AssetClassAlias, ClassGroup, Field, Frequency, SeverityLevel, SeverityScale,
                              Site, ValueList, ValueListItem)
from sara.core.packages import CLIENT, DEFINITIONS
from sara.modules.class_library.models import TaskList
from sara.modules.packages import engine
from sara.modules.packages import format as fmt

pytestmark = pytest.mark.django_db

from tests.test_packages_layer1 import LAYER1  # noqa: E402


def wipe_definitions():
    TaskList.objects.all().delete()
    AssetClassAlias.objects.all().delete()
    AssetClass.objects.all().delete()
    while ClassGroup.objects.exists():
        ClassGroup.objects.filter(children__isnull=True).delete()
    Field.objects.all().delete()
    ValueListItem.objects.all().delete()
    ValueList.objects.all().delete()


def test_definitions_round_trip_into_an_emptied_install():
    group = ClassGroup.objects.filter(parent__isnull=False).first() or ClassGroup.objects.first()
    a = AssetClass.objects.create(group=group, name="Alpha", billable=True)
    AssetClassAlias.objects.create(asset_class=a, alias="Alph")
    TaskList.objects.create(asset_class=a, frequency=Frequency.objects.first(), tasks=["one", "two"])
    first = fmt.read(engine.build(LAYER1, name="All", layer=DEFINITIONS))
    # the seeded install shows everything same, nothing new or clashing
    for s in engine.preview(first):
        assert s["new"] == 0 and s["clash"] == 0, s["key"]
    wipe_definitions()
    assert not ClassGroup.objects.exists() and not Field.objects.exists()
    engine.apply(first)
    second = fmt.read(engine.build(LAYER1, name="All", layer=DEFINITIONS))
    assert second.sections == first.sections


def test_changed_record_is_a_clash_and_left_alone_unless_chosen():
    package = fmt.read(engine.build(["frequencies"], name="F", layer=DEFINITIONS))
    f = Frequency.objects.first()
    months = f.months
    Frequency.objects.filter(pk=f.pk).update(months=months + 100)
    prev = engine.preview(package)[0]
    assert prev["clash"] == 1 and prev["new"] == 0
    engine.apply(package)
    f.refresh_from_db()
    assert f.months == months + 100
    row = next(r for r in prev["rows"] if r["status"] == "clash")
    engine.apply(package, None, {"frequencies": {row["key"]: "file"}})
    f.refresh_from_db()
    assert f.months == months


def test_client_setup_round_trip_with_definitions_from_the_file(settings, tmp_path):
    from sara.core.tests.helpers import make_asset
    from sara.modules.customer_reports.tests.helpers import make_template
    from sara.modules.pricing.models import RateLine
    from sara.modules.work_order_rules.models import WorkOrderRule
    from tests.test_quote_builder import rate, world

    settings.MEDIA_ROOT = tmp_path / "media"
    contract, site, _ = world()
    cls = AssetClass.objects.get(name="Test camera") if AssetClass.objects.filter(name="Test camera").exists() \
        else make_asset(site).asset_class
    rate(contract, "55.00")
    TaskList.objects.create(asset_class=cls, frequency=Frequency.objects.get(code="6M"), tasks=["look"])
    make_template(client=contract.client, name="Defects")
    WorkOrderRule.objects.create(contract=contract, site=site, class_group=cls.group,
                                 frequency=Frequency.objects.get(code="6M"), valid_from=datetime.date(2026, 2, 1))
    code = contract.client.code
    keys = ["clients", "sites", "locations", "contracts", "rate_lines", "work_order_rules", "customer_templates",
            "task_list_presets"]
    blob = engine.build(keys, name="c", layer=CLIENT, scope={"client": code})
    first = fmt.read(blob)
    assert {"class_tree", "frequencies"} <= set(first.sections)
    # the source install's rows go; the classes the client uses go too (the file carries them)
    from sara.core.models import Asset, Contract, Location

    Asset.objects.all().delete()
    WorkOrderRule.objects.all().delete()
    RateLine.objects.all().delete()
    TaskList.objects.all().delete()
    from sara.modules.customer_reports.models import CustomerTemplate

    CustomerTemplate.objects.all().delete()
    Location.objects.all().delete()
    SeverityLevel.objects.filter(scale__contract__isnull=False).delete()
    SeverityScale.objects.filter(contract__isnull=False).delete()
    Contract.objects.all().delete()
    Site.objects.all().delete()
    AssetClassAlias.objects.all().delete()
    AssetClass.objects.filter(name=cls.name).delete()
    from sara.core.models import Client

    Client.objects.filter(code=code).delete()
    second = fmt.read(blob)
    assert any(s["new"] for s in engine.preview(second))
    engine.apply(second)
    again = fmt.read(engine.build(keys, name="c", layer=CLIENT, scope={"client": code}))
    assert again.sections == first.sections
    assert set(again.files) == set(first.files) and first.files
