"""Stage 3b-1 section 4: format 3 columns, initials warning, Tasks sheet from covered work order pairs."""
import io
from datetime import date

import pytest
from openpyxl import load_workbook

from sara.core.models import AssetClass, ClassGroup, Location, SeverityLevel, SeverityScale, Technician
from sara.core.tests.helpers import freq, make_asset, make_contract, make_site, contract_for
from sara.modules.class_library import api as class_api
from sara.modules.rounds import api
from sara.modules.rounds.models import CORE_KEYS, ROUND_ENTRY_KEYS, WorkbookCopy
from sara.modules.rounds.workbook import row_checksum
from sara.modules.work_order_rules.api import upsert_rule

pytestmark = pytest.mark.django_db

NEW_KEYS = ["tech_notes", "defect_material", "defect_labour", "defect_plant"]


@pytest.fixture(autouse=True)
def _media(media_root):
    return media_root


@pytest.fixture
def world():
    contract = make_contract()
    scale = SeverityScale.objects.create(name="S", contract=contract)
    SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    site = make_site(contract, code="F3S")
    site.capture_blank_levels = True  # 4a12 A3: a site setting, off by default
    site.save()
    loc = Location.objects.create(site=site, level1="Block A", level2="Ground", level3="Main")
    cctv = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV", parent__isnull=True), name="F3 Cam")[0]
    acs = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="Access Control", parent__isnull=True), name="F3 Rdr")[0]
    make_asset(site, location=loc, asset_class=cctv)
    make_asset(site, location=loc, asset_class=acs)
    Technician.objects.create(initials="AA", name="Alpha")
    class_api.set_task_list(cctv.pk, freq("6M").pk, ["Preset step"])
    class_api.set_task_list(cctv.pk, freq("6M").pk, ["Site step"], site_id=site.pk)
    # CCTV is covered at 6M only; Access Control has no rule at all
    upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=cctv.group_id,
                frequency_id=freq("6M").pk, valid_from=date(2027, 1, 1))
    rid = api.plan_round(site.pk, contract_for(site).pk, "f3", ["6M", "12M"], date(2027, 3, 1), date(2027, 3, 31))
    (cid,) = api.allocate(rid, [{"technicians": ["AA"], "by": "all"}])
    api.generate(cid)
    wb = load_workbook(io.BytesIO(WorkbookCopy.objects.get(pk=cid).file.read()))
    return {"wb": wb, "contract": contract, "cid": cid}


def test_tasks_sheet_lists_only_covered_pairs_with_site_list(world):
    ws = world["wb"]["Tasks"]
    assert [c.value for c in ws[1]] == ["Subsystem", "Asset class", "Frequency", "Step", "Task"]
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=2)]
    assert rows == [["CCTV", "F3 Cam", "6M", 1, "Site step"]]  # no Access Control rows, no 12M rows, site list wins
    assert ws.auto_filter.ref == "A1:E2" and ws.protection.sheet
    assert [ws.column_dimensions[c].width for c in "ABCDE"] == [24, 30, 12, 8, 80]


def test_new_columns_are_entry_columns_after_date_serviced(world):
    assert CORE_KEYS[CORE_KEYS.index("date_serviced") + 1:][:len(NEW_KEYS)] == NEW_KEYS  # then the 4a9 info columns
    assert set(NEW_KEYS) <= set(ROUND_ENTRY_KEYS)
    ws = world["wb"]["CCTV"]
    keys = [c.value for c in ws[1]]
    assert keys[keys.index("date_serviced") + 1:][:4] == NEW_KEYS
    labels = [c.value for c in ws[2]]
    assert "Tech notes (internal)" in labels and "Plant / equipment required" in labels
    assert ws.column_dimensions[ws.cell(row=1, column=keys.index("tech_notes") + 1).column_letter].width == 40


def test_checksum_ignores_new_entry_columns(world):
    ws = world["wb"]["CCTV"]
    keys = {c.value: c.column for c in ws[1] if c.value}
    pairs = []
    for key, col in keys.items():
        if col < 3 or key in ROUND_ENTRY_KEYS:
            continue
        v = ws.cell(row=3, column=col).value
        pairs.append((key, "" if v is None else (v.date().isoformat() if hasattr(v, "date") else str(v))))
    assert ws.cell(row=3, column=2).value == row_checksum(ws.cell(row=3, column=1).value, pairs)
    assert not {k for k, _ in pairs} & set(NEW_KEYS)


def test_help_has_the_two_new_lines(world):
    lines = {c.value for row in world["wb"]["Help"].iter_rows() for c in row if c.value}
    assert "Two technicians on one asset: type both sets of initials joined with /, for example AB/CD." in lines
    assert ("The Tasks sheet lists only the work your work orders cover. Use its filter buttons to show one "
            "subsystem or class.") in lines
    meta = {r[0].value: r[1].value for r in world["wb"]["Meta"].iter_rows(min_col=1, max_col=2)}
    assert meta["sara_format"] == "3"


def test_normaliser_turns_refs_inside_text_into_tokens(world):
    from openpyxl import Workbook

    from sara.modules.rounds.normalise import workbook_to_json

    wb = Workbook()
    ws = wb.active
    ws.title = "S"
    ws["A3"], ws["C3"], ws["C4"] = "A000123", "CA-A000123", "CA-A000999"  # second ref is not a row ref: left as is
    meta = wb.create_sheet("Meta")
    meta["A1"], meta["B1"] = "sara_format", "3"
    buf = io.BytesIO()
    wb.save(buf)
    cells = workbook_to_json(buf.getvalue())["sheets"][0]["cells"]
    assert cells["A3"] == "@1" and cells["C3"] == "CA-@1" and cells["C4"] == "CA-A000999"


def test_tasks_sheet_supersede_keeps_highest_covered_frequency_each_keeps_all(world):
    from sara.core.models import Contract
    from sara.modules.rounds.models import WorkbookCopy as Copy

    contract = Contract.objects.get(pk=world["contract"].pk)
    site = contract.client.sites.get()
    cctv = ClassGroup.objects.get(name="CCTV", parent__isnull=True)
    upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=cctv.pk,
                frequency_id=freq("12M").pk, valid_from=date(2027, 1, 1))
    cls = AssetClass.objects.get(name="F3 Cam")
    class_api.set_task_list(cls.pk, freq("12M").pk, ["Annual step"], site_id=site.pk)

    def frequencies(rule):
        Contract.objects.filter(pk=contract.pk).update(multi_frequency_rule=rule)
        copy = Copy.objects.get(pk=world["cid"])
        api.generate(copy.pk)
        wb = load_workbook(io.BytesIO(Copy.objects.get(pk=copy.pk).file.read()))
        return sorted({r[2].value for r in wb["Tasks"].iter_rows(min_row=2)})

    assert frequencies("each") == ["12M", "6M"]
    assert frequencies("supersede") == ["12M"]


def test_tasks_sheet_supersede_applies_to_a_covered_class_with_no_assets_on_the_copy(world):
    from sara.core.models import Contract
    from sara.modules.rounds.models import WorkbookCopy as Copy

    contract = Contract.objects.get(pk=world["contract"].pk)
    site = contract.client.sites.get()
    cctv = ClassGroup.objects.get(name="CCTV", parent__isnull=True)
    spare = AssetClass.objects.create(group=cctv, name="F3 Spare")  # no asset of it on the copy
    upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=cctv.pk,
                frequency_id=freq("12M").pk, valid_from=date(2027, 1, 1))  # rules now: 6M and 12M
    class_api.set_task_list(spare.pk, freq("6M").pk, ["Spare six-monthly"])
    class_api.set_task_list(spare.pk, freq("12M").pk, ["Spare annual"])

    def spare_rows(rule):
        Contract.objects.filter(pk=contract.pk).update(multi_frequency_rule=rule)
        api.generate(world["cid"])
        wb = load_workbook(io.BytesIO(Copy.objects.get(pk=world["cid"]).file.read()))
        return [(r[2].value, r[4].value) for r in wb["Tasks"].iter_rows(min_row=2) if r[1].value == "F3 Spare"]

    assert spare_rows("each") == [("6M", "Spare six-monthly"), ("12M", "Spare annual")]
    assert spare_rows("supersede") == [("12M", "Spare annual")]


def test_no_to_capture_column_cells_are_shaded_with_a_comment_and_help_line(world):
    """4a12 A4: the To capture column is gone; a missing cell is shaded and carries the Company details comment."""
    ws = world["wb"]["CCTV"]
    keys = [c.value for c in ws[1]]
    assert "to_capture" not in keys and "to_capture" not in ROUND_ENTRY_KEYS and "to_capture" not in CORE_KEYS
    assert keys.index("open_defects") > keys.index("date_serviced")
    cell = ws.cell(row=3, column=keys.index("level4") + 1)  # the test asset's location has levels 1 to 3 only
    assert cell.fill.start_color.rgb.endswith("FFF2CC")
    assert cell.comment is not None and cell.comment.text == "Missing: capture on site"
    assert ws.cell(row=3, column=keys.index("level1") + 1).fill.fill_type is None
    assert ws.cell(row=3, column=keys.index("level1") + 1).comment is None
    help_text = "\n".join(str(c.value) for c in world["wb"]["Help"]["A"])
    assert "Shaded cells" in help_text and "Open defects" in help_text and "To capture" not in help_text
    assert "open_defects" in ROUND_ENTRY_KEYS  # left out of the checksum


def test_level_cells_are_not_shaded_when_the_site_setting_is_off(world):
    from sara.core.models import Site

    Site.objects.filter(code="F3S").update(capture_blank_levels=False)
    from sara.modules.rounds import api as rounds_api

    (cid,) = [world["cid"]]
    rounds_api.generate(cid)
    wb = load_workbook(io.BytesIO(WorkbookCopy.objects.get(pk=cid).file.read()))
    ws = wb["CCTV"]
    keys = [c.value for c in ws[1]]
    assert ws.cell(row=3, column=keys.index("level4") + 1).fill.fill_type is None


def test_the_comment_text_is_the_company_details_setting(world):
    from sara.core.models import CompanyDetails

    details = CompanyDetails.load()
    details.capture_missing_text = "Fill me in (fictional)"
    details.save()
    from sara.modules.rounds import api as rounds_api

    rounds_api.generate(world["cid"])
    ws = load_workbook(io.BytesIO(WorkbookCopy.objects.get(pk=world["cid"]).file.read()))["CCTV"]
    keys = [c.value for c in ws[1]]
    assert ws.cell(row=3, column=keys.index("level4") + 1).comment.text == "Fill me in (fictional)"
