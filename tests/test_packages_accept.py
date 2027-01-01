"""Stage 4d fix, item 2 (accept): a package of every section from the scenario install, applied into the emptied
install, previews as all `same` and re-exports identical JSON. One test over every provider at once: a provider
that compares something other than what it exports, or writes something other than it exports, fails here."""
import datetime
import io
import json
from decimal import Decimal

import pytest
from django.core.management import call_command

from sara.core.models import AssetClass, ClassGroup, Client, Frequency, Site
from sara.core.packages import CLIENT, DEFINITIONS
from sara.modules.packages import engine
from sara.modules.packages import format as fmt

pytestmark = pytest.mark.django_db(transaction=True)


def scenario_install(settings, tmp_path):
    """The demo install plus one of everything a provider could hold, filled the way the importers fill it."""
    from sara.core.tests.helpers import make_asset
    from sara.modules.class_library.models import TaskList
    from sara.modules.completed_import.models import CompletedColumn, CompletedMapping, CompletedValueMap
    from sara.modules.customer_reports.tests.helpers import make_template
    from sara.modules.reference_import.models import (AssetIdColumnMapping, RateClassMapping, RateColumnMapping,
                                                      RateFrequencyMapping, TaskFrequencyMapping, TaskImportMapping)
    from sara.modules.register_import.models import ImportAlias, ImportColumn, ImportMapping

    settings.MEDIA_ROOT = tmp_path / "media"
    call_command("sara_demo", "--seed", "1", stdout=io.StringIO())
    client = Client.objects.get(code="DEMO")
    contract = client.contracts.first()
    site = Site.objects.filter(client=client).order_by("code").first()
    # the class tree: every group with its own order, a class with several aliases, a deeper group
    for n, g in enumerate(ClassGroup.objects.order_by("name"), start=1):
        ClassGroup.objects.filter(pk=g.pk).update(order=(n * 7) % 5)
    top = ClassGroup.objects.get(name="CCTV", parent__isnull=True)
    deep = ClassGroup.objects.create(parent=top, name="Deep", order=3)
    cls = AssetClass.objects.get(name="Demo Fixed Camera")
    other = AssetClass.objects.create(group=deep, name="Deep thing")
    for alias in ("Zeta cam", "Alpha cam", "Mid cam"):
        cls.aliases.create(alias=alias)
    asset = make_asset(site, asset_class=cls)  # an asset holds the site's counter; never exported
    assert asset.pk
    # task lists: presets and a site's own, two classes sharing one imported list
    f6, f12 = Frequency.objects.get(code="6M"), Frequency.objects.get(code="12M")
    TaskList.objects.create(asset_class=other, frequency=f6, tasks=["one", "two"])
    for c in (cls, other):
        TaskList.objects.update_or_create(asset_class=c, frequency=f12, site=site,
                                          defaults={"tasks": ["z first", "a second", "m third"]})
    # the saved choices of the importers, columns created in an order that is not sorted
    m = ImportMapping.objects.create(client=client, name="Reg", heading_row=3, repeated_barcodes="substitute",
                                     substitute_column="Asset Ref")
    for heading, target in (("Zone", "level3"), ("Bldg", "level1"), ("Skip 2", "ignore"), ("Desc", "field:description"),
                            ("Skip 1", "ignore"), ("Type", "class"), ("Note", "field:notes"), ("Skip 3", "ignore")):
        ImportColumn.objects.create(mapping=m, heading=heading, target=target)
    for src in ("6", "2", "10"):
        ImportAlias.objects.create(mapping=m, field_key="condition", source_text=src, target="5")
    cm = CompletedMapping.objects.create(client=client, name="Done", heading_row=2)
    for heading, target in (("Tech", "technician"), ("Date", "date"), ("Ref", "asset_ref")):
        CompletedColumn.objects.create(mapping=cm, heading=heading, target=target)
    for src in ("y", "n", "x"):
        CompletedValueMap.objects.create(mapping=cm, column_key="outcome", source=src, target="pass")
    tm = TaskImportMapping.objects.create(client=client, source_subsystem="CCTV", source_type="Cameras")
    tm.classes.set([other, cls])
    TaskFrequencyMapping.objects.create(client=client, source_text="Six monthly", frequency=f6)
    RateColumnMapping.objects.create(client=client, target="price", heading="Rate")
    RateColumnMapping.objects.create(client=client, target="class", heading="Type")
    RateClassMapping.objects.create(client=client, source_text="Cameras", asset_class=cls)
    RateFrequencyMapping.objects.create(client=client, source_text="Annual", frequency=f12)
    AssetIdColumnMapping.objects.create(client=client, target="ref", heading="Asset Ref")
    make_template(client=client, name="Defects")
    assert contract and datetime and Decimal


def every_section(keys, layer, scope):
    return fmt.read(engine.build(keys, name="All", layer=layer, scope=scope))


def sections_json(package):
    return json.dumps(package.sections, sort_keys=True, ensure_ascii=False)


def test_every_section_applied_into_the_emptied_install_previews_same_and_re_exports_identical(settings, tmp_path):
    scenario_install(settings, tmp_path)
    provs = engine.providers()
    definition_keys = [k for k, p in provs.items() if p.layer == DEFINITIONS]
    client_keys = [k for k, p in provs.items() if p.layer == CLIENT]
    scope = {"client": "DEMO"}
    packages = [every_section(definition_keys, DEFINITIONS, None), every_section(client_keys, CLIENT, scope)]
    assert {s for p in packages for s in p.sections} >= set(provs)
    assert all(p.sections.get(k) for p in packages for k in ("class_tree",))
    call_command("flush", interactive=False, verbosity=0, inhibit_post_migrate=True)  # the emptied install
    assert not Client.objects.exists() and not ClassGroup.objects.exists()
    for package in packages:
        engine.apply(package)
    for package in packages:
        for sec in engine.preview(package):
            bad = [(r["key"], r["diff"]) for r in sec["rows"] if r["status"] != "same"]
            assert not bad, (sec["key"], bad[:3])
        again = every_section(list(package.sections), package.layer, package.scope)
        assert sections_json(again) == sections_json(package)
        assert again.files == package.files


def test_a_file_with_the_same_lists_in_another_order_previews_same(settings, tmp_path):
    scenario_install(settings, tmp_path)
    package = every_section(["clients", "register_import_mappings", "completed_import_mappings"], CLIENT,
                            {"client": "DEMO"})
    for key in ("register_import_mappings", "completed_import_mappings"):
        for row in package.sections[key]:
            for name in ("columns", "aliases", "value_maps"):
                if name in row:
                    row[name].reverse()
    for sec in engine.preview(package):
        assert {r["status"] for r in sec["rows"]} <= {"same"}, sec["key"]


def test_several_ignored_columns_are_all_written(settings, tmp_path):
    from sara.modules.register_import.models import ImportColumn

    scenario_install(settings, tmp_path)
    package = every_section(["clients", "register_import_mappings"], CLIENT, {"client": "DEMO"})
    ImportColumn.objects.filter(mapping__name="Reg", target="ignore").delete()
    engine.apply(package, None, {"register_import_mappings": {"*": "file"}})
    assert ImportColumn.objects.filter(mapping__name="Reg", target="ignore").count() == 3
