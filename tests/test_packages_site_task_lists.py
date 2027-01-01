"""Stage 4d fix 1: a client's site task lists travel in the client setup file, with the task list import's choices."""
import datetime
import io

import pytest
from openpyxl import load_workbook

import sara.modules.class_library.api as library
from sara.core.models import AssetClass, ClassGroup, Frequency, SeverityLevel, SeverityScale
from sara.core.packages import CLIENT
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.class_library.models import TaskList
from sara.modules.packages import engine
from sara.modules.packages import format as fmt
from sara.modules.reference_import import tasklists as tl
from sara.modules.reference_import.models import TaskFrequencyMapping, TaskImportMapping
from sara.modules.register_import import api as register_api
from sara.modules.register_import.tests.xlsx import workbook
from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.normalise import workbook_to_json
from sara.modules.work_order_rules.models import WorkOrderRule

pytestmark = pytest.mark.django_db
HEAD = ["Sub-System", "Asset Type", "Maintenance Type", "TaskNo", "Task Description", "Active Task"]
ROWS = [["Access", "Card Readers", "6 Monthly", "2", "Clean", "Yes"],
        ["Access", "Card Readers", "6 Monthly", "1", "Test read", "Yes"],
        ["Access", "Card Readers", "Weekly", "1", "Walk past", "Yes"]]
KEYS = ["clients", "sites", "locations", "contracts", "work_order_rules", "site_task_lists",
        "reference_import_mappings"]


@pytest.fixture
def world():
    contract = make_contract()
    scale = SeverityScale.objects.create(name="Scale", contract=contract)
    for n, name in enumerate(("Critical", "Major", "Minor"), start=1):
        SeverityLevel.objects.create(scale=scale, rank=n, name=name)
    site = make_site(contract)
    group = ClassGroup.objects.get(name="CCTV")
    reader = AssetClass.objects.get_or_create(group=group, name="Card Reader")[0]
    keypad = AssetClass.objects.get_or_create(group=group, name="Card Reader Keypad")[0]
    f6 = Frequency.objects.get(code="6M")
    WorkOrderRule.objects.create(contract=contract, site=site, class_group=group, frequency=f6,
                                 valid_from=datetime.date(2026, 1, 1), client_wo="WO1")
    for cls in (reader, keypad):
        make_asset(site, asset_class=cls)
    sheet = register_api.read(workbook([HEAD, *ROWS]), "Register", 1)
    parsed = tl.parse(sheet, tl.guess_columns(sheet.headings))
    choices = tl.Choices({("access", "card readers"): {reader.pk, keypad.pk}},
                         {"6 monthly": f6.pk, "weekly": None})
    tl.apply(tl.build_preview(parsed, choices, [site]), replace=True)
    tl.save_choices(site.client_id, parsed, choices)
    return contract, site, reader, keypad


def tasks_sheet(data):
    rows = [[c.value for c in r] for r in load_workbook(io.BytesIO(data))["Tasks"].iter_rows(min_row=2)]
    return {(r[1], r[2]): [] for r in rows} | {k: [r[4] for r in rows if (r[1], r[2]) == k]
                                               for k in {(r[1], r[2]) for r in rows}}


def round_workbook(site, contract):
    rid = rounds_api.plan_round(site.pk, contract.pk, "R1", ["6M"], datetime.date(2027, 3, 1),
                                datetime.date(2027, 3, 31))
    (cid,) = rounds_api.allocate(rid, [{"technicians": [], "by": "all"}])
    return rounds_api.generate(cid)


def test_two_classes_sharing_one_imported_list_round_trip(world):
    contract, site, reader, keypad = world
    before = round_workbook(site, contract)
    shown = tasks_sheet(before)
    assert shown[("Card Reader", "6M")] == shown[("Card Reader Keypad", "6M")] == ["Test read", "Clean"]
    code = contract.client.code
    package = fmt.read(engine.build(KEYS, name="c", layer=CLIENT, scope={"client": code}))
    rows = package.sections["site_task_lists"]
    assert [(r["class"].rpartition(" / ")[2], r["frequency"], r["tasks"]) for r in rows] == [
        ("Card Reader", "6M", ["Test read", "Clean"]), ("Card Reader Keypad", "6M", ["Test read", "Clean"])]
    assert {"kind": "task_import", "subsystem": "Access", "type": "Card Readers",
            "classes": sorted(r["class"] for r in rows)} in package.sections["reference_import_mappings"]
    assert {"kind": "task_frequency", "text": "Weekly", "frequency": ""} in package.sections[
        "reference_import_mappings"]
    statuses = {s["key"]: s for s in engine.preview(package)}
    assert statuses["site_task_lists"]["same"] == 2 and not statuses["site_task_lists"]["clash"]

    TaskList.objects.filter(site=site).delete()
    TaskImportMapping.objects.all().delete()
    TaskFrequencyMapping.objects.all().delete()
    statuses = {s["key"]: s for s in engine.preview(package)}
    assert statuses["site_task_lists"]["new"] == 2 and statuses["reference_import_mappings"]["new"] == 3
    engine.apply(package)

    assert library.get_task_list(reader.pk, Frequency.objects.get(code="6M").pk, site.pk) == ["Test read", "Clean"]
    assert TaskImportMapping.objects.get().classes.count() == 2
    assert TaskFrequencyMapping.objects.get(source_text="Weekly").frequency_id is None
    assert workbook_to_json(round_workbook(site, contract)) == workbook_to_json(before)
    again = fmt.read(engine.build(KEYS, name="c", layer=CLIENT, scope={"client": code}))
    assert again.sections == package.sections


def test_a_changed_site_list_is_a_clash_kept_unless_the_file_is_chosen(world):
    contract, site, reader, _ = world
    package = fmt.read(engine.build(KEYS, name="c", layer=CLIENT, scope={"client": contract.client.code}))
    library.set_task_list(reader.pk, Frequency.objects.get(code="6M").pk, ["Only this"], site_id=site.pk)
    sec = next(s for s in engine.preview(package) if s["key"] == "site_task_lists")
    assert (sec["same"], sec["clash"]) == (1, 1)
    engine.apply(package)
    assert TaskList.objects.get(site=site, asset_class=reader).tasks == ["Only this"]
    row = next(r for r in sec["rows"] if r["status"] == "clash")
    engine.apply(package, ["site_task_lists"], {"site_task_lists": {row["key"]: "file"}})
    assert TaskList.objects.get(site=site, asset_class=reader).tasks == ["Test read", "Clean"]
