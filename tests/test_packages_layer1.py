"""Layer 1 sections: every provider exports, previews new / same / clash, applies with both choices (brief 4.2, 4.3)."""
import pytest

from sara.core import registry
from sara.core.models import (AssetClass, AssetClassAlias, ClassGroup, Field, Frequency, SeverityLevel, SeverityScale, ValueList,
                              ValueListItem)
from sara.core.packages import DEFINITIONS, ImportFailure, PackageError
from sara.modules.class_library.models import TaskList
from sara.modules.packages import engine
from sara.modules.packages import format as fmt
from sara.modules.pricing.models import LabourClass, LabourRole, WorkType

pytestmark = pytest.mark.django_db

LAYER1 = ["class_tree", "fields", "value_list_groups", "value_lists", "frequencies", "severity_presets",
          "task_list_presets", "labour_classes", "labour_roles", "work_types"]


def export_all(keys=None):
    return fmt.read(engine.build(keys or LAYER1, name="All", layer=DEFINITIONS))


def section(package, key):
    return next(s for s in engine.preview(package) if s["key"] == key)


def statuses(package, key):
    return {r["key"]: r for r in section(package, key)["rows"]}


@pytest.fixture
def pkg(db):
    """The seeded install plus two classes, an alias and a task list (the seed has groups only)."""
    group = ClassGroup.objects.filter(parent__isnull=False).first() or ClassGroup.objects.first()
    a = AssetClass.objects.create(group=group, name="Alpha", billable=True)
    AssetClass.objects.create(group=group, name="Beta", billable=True)
    AssetClassAlias.objects.create(asset_class=a, alias="Alph")
    TaskList.objects.create(asset_class=a, frequency=Frequency.objects.first(), tasks=["one"])
    return export_all()


def test_every_layer1_section_is_registered_with_dependencies_first():
    provs = {p.key: p for p in registry.package_providers()}
    assert set(LAYER1) <= set(provs) and all(provs[k].layer == DEFINITIONS for k in LAYER1)
    ordered, _ = engine.with_dependencies(["task_list_presets"])
    assert ordered.index("class_tree") < ordered.index("task_list_presets")
    assert ordered.index("frequencies") < ordered.index("task_list_presets")
    ordered, notes = engine.with_dependencies(["value_lists"])
    assert ordered.index("value_list_groups") < ordered.index("value_lists")
    assert ("value_list_groups", "value_lists") in notes


def test_seeded_install_exports_something_and_no_ids(pkg):
    for key in ("class_tree", "fields", "value_lists", "frequencies", "severity_presets"):
        assert pkg.sections[key], key
    keys = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                keys.add(k)
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(pkg.sections)
    assert not {k for k in keys if k == "id" or k.endswith("_id")}


def test_export_is_deterministic_and_own_export_is_all_same(pkg):
    assert export_all().sections == pkg.sections
    for s in engine.preview(pkg):
        assert s["new"] == 0 and s["clash"] == 0 and s["same"] == s["count"], s["key"]
    results = engine.apply(pkg)
    assert all(r["new"] == r["updated"] == r["kept"] == 0 for r in results)
    assert export_all().sections == pkg.sections


def test_class_tree_new_group_class_and_alias(pkg):
    pkg.sections["class_tree"] += [
        {"kind": "group", "path": "CCTV / Zed", "order": 3},
        {"kind": "class", "path": "CCTV / Zed / Widget", "requires_barcode": True, "container": False,
         "billable": False, "rate_variant_required": True, "aliases": ["Widgety"]}]
    rows = statuses(pkg, "class_tree")
    assert rows["group: CCTV / Zed"]["status"] == rows["class: CCTV / Zed / Widget"]["status"] == "new"
    engine.apply(pkg, ["class_tree"])
    widget = AssetClass.objects.get(name="Widget")
    assert widget.group.path() == "CCTV / Zed" and widget.requires_barcode and not widget.billable
    assert widget.rate_variant_required and widget.alias_list == ["Widgety"]
    assert ClassGroup.objects.get(name="Zed").order == 3


def test_class_tree_clash_kept_then_file_chosen(pkg):
    cls = AssetClass.objects.filter(container=False).first()
    path = f"class: {cls.group.path()} / {cls.name}"
    cls.container, cls.requires_barcode = True, True
    cls.save()
    row = statuses(pkg, "class_tree")[path]
    assert row["status"] == "clash" and "container" in {d["field"] for d in row["diff"]}
    engine.apply(pkg, ["class_tree"])
    cls.refresh_from_db()
    assert cls.container is True  # keep mine is the default
    engine.apply(pkg, ["class_tree"], {"class_tree": {path: "file"}})
    cls.refresh_from_db()
    assert cls.container is False


def test_star_choice_uses_the_file_for_every_clash(pkg):
    AssetClass.objects.update(billable=False)
    assert engine.apply(pkg, ["class_tree"], {"class_tree": {"*": "file"}})[0]["updated"] > 0
    assert section(pkg, "class_tree")["clash"] == 0


def test_alias_clash_names_the_row_and_rolls_back(pkg):
    cls = AssetClass.objects.first()
    pkg.sections["class_tree"].append(
        {"kind": "class", "path": f"{cls.group.path()} / Fresh", "requires_barcode": False, "container": False,
         "billable": True, "rate_variant_required": False, "aliases": [cls.name]})
    with pytest.raises(ImportFailure, match="Fresh"):
        engine.apply(pkg, ["class_tree"])
    assert not AssetClass.objects.filter(name="Fresh").exists()


def test_value_list_items_order_and_retired_kept(pkg):
    group = ValueList.objects.first().group.name
    pkg.sections["value_lists"].append({
        "key": "zz-list", "name": "ZZ", "group": group, "active": True,
        "items": [{"value": "a", "order": 2, "retired_at": None},
                  {"value": "b", "order": 1, "retired_at": "2026-05-01T00:00:00+00:00"}]})
    engine.apply(pkg, ["value_lists"])
    out = next(r for r in export_all().sections["value_lists"] if r["key"] == "zz-list")
    assert [i["value"] for i in out["items"]] == ["b", "a"]
    assert out["items"][0]["retired_at"].startswith("2026-05-01") and out["items"][1]["retired_at"] is None


def test_value_list_clash_keeps_extra_items(pkg):
    vl = ValueList.objects.filter(items__isnull=False).first()
    ValueListItem.objects.create(value_list=vl, value="Extra mine", order=99)
    item = vl.items.exclude(value="Extra mine").first()
    item.order = 50
    item.save()
    assert statuses(pkg, "value_lists")[vl.key]["status"] == "clash"
    engine.apply(pkg, ["value_lists"], {"value_lists": {vl.key: "file"}})
    assert vl.items.filter(value="Extra mine").exists()  # nothing is ever deleted
    item.refresh_from_db()
    assert item.order != 50


def test_fields_new_with_subsystem_restriction(pkg):
    row = pkg.sections["fields"][0]
    group = ClassGroup.objects.filter(parent__isnull=True).first()
    pkg.sections["fields"].append({**row, "key": "zz_field", "role": "", "type": "text", "value_list": None,
                                   "groups": [group.name], "classes": [], "label": "ZZ"})
    engine.apply(pkg, ["fields"])
    made = Field.objects.get(key="zz_field")
    assert list(made.applies_to_groups.all()) == [group] and made.audience == row["audience"]


def test_field_with_a_missing_value_list_names_the_row(pkg):
    row = next(r for r in pkg.sections["fields"] if r["type"] == "list" and r["value_list"])
    pkg.sections["fields"].append({**row, "key": "zz_bad", "role": "", "value_list": "no-such-list"})
    with pytest.raises(ImportFailure, match="zz_bad"):
        engine.apply(pkg, ["fields"])
    assert not Field.objects.filter(key="zz_bad").exists()


def test_frequencies_new_and_clash(pkg):
    f = Frequency.objects.first()
    f.months += 100
    f.save()
    pkg.sections["frequencies"].append({"code": "ZZ9", "months": 9})
    rows = statuses(pkg, "frequencies")
    assert rows[f.code]["status"] == "clash" and rows["ZZ9"]["status"] == "new"
    engine.apply(pkg, ["frequencies"], {"frequencies": {f.code: "file"}})
    f.refresh_from_db()
    assert f.months < 100 and Frequency.objects.filter(code="ZZ9").exists()


def test_severity_presets_exclude_contract_scales(pkg):
    SeverityScale.objects.create(name="Contract one", is_preset=False)
    assert "Contract one" not in [r["name"] for r in export_all().sections["severity_presets"]]
    lvl = SeverityLevel.objects.filter(scale__is_preset=True).first()
    lvl.colour = "teal"
    lvl.save()
    assert statuses(pkg, "severity_presets")[lvl.scale.name]["status"] == "clash"
    engine.apply(pkg, ["severity_presets"], {"severity_presets": {lvl.scale.name: "file"}})
    lvl.refresh_from_db()
    assert lvl.colour != "teal"


def test_task_list_presets_leave_site_lists_out(pkg):
    tl = TaskList.objects.filter(site__isnull=True).first()
    assert tl is not None and len(pkg.sections["task_list_presets"]) == TaskList.objects.filter(site__isnull=True).count()
    tl.tasks = ["changed"]
    tl.save()
    assert any(r["status"] == "clash" for r in statuses(pkg, "task_list_presets").values())
    engine.apply(pkg, ["task_list_presets"], {"task_list_presets": {"*": "file"}})
    tl.refresh_from_db()
    assert tl.tasks != ["changed"]


def test_labour_sections_keep_decimals(pkg):
    lc = LabourClass.objects.create(name="ZLC")
    LabourRole.objects.create(labour_class=lc, name="Tech", default_rate="85.5", min_charge_hours="2", cost_rate="40")
    WorkType.objects.create(name="ZWT", multiplier="1.5")
    p = export_all()
    assert {"role": "ZLC / Tech", "default_rate": "85.50", "min_charge_hours": "2.00", "cost_rate": "40.00"} \
        in p.sections["labour_roles"]
    assert {"name": "ZWT", "multiplier": "1.50"} in p.sections["work_types"]
    LabourRole.objects.filter(name="Tech").update(default_rate="99")
    assert statuses(p, "labour_roles")["ZLC / Tech"]["status"] == "clash"
    engine.apply(p, ["labour_roles"])
    assert str(LabourRole.objects.get(name="Tech").default_rate) == "99.00"
    engine.apply(p, ["labour_roles"], {"labour_roles": {"ZLC / Tech": "file"}})
    assert str(LabourRole.objects.get(name="Tech").default_rate) == "85.50"


def test_a_failed_row_in_a_later_section_rolls_back_earlier_sections(pkg):
    pkg.sections["frequencies"].append({"code": "ZZ8", "months": 8})
    pkg.sections["fields"].append({**pkg.sections["fields"][0], "key": "zz_two", "role": "", "value_list": "nope",
                                   "type": "list"})
    with pytest.raises(ImportFailure, match="zz_two"):
        engine.apply(pkg, ["frequencies", "fields"])
    assert not Frequency.objects.filter(code="ZZ8").exists()


def test_names_holding_the_path_separator_are_refused_at_export():
    ClassGroup.objects.create(name="Bad / Name")
    with pytest.raises(PackageError, match="Rename"):
        export_all(["class_tree"])
