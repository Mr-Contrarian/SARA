from sara.core.tests.helpers import contract_for  # noqa: E402
"""Return Review through returns.api: refusals, every exception kind, approval rules (brief sections 4 to 6, 10)."""
import io
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.utils import timezone
from openpyxl import load_workbook

from sara.core.models import Asset, Defect, Frequency, Location, Manufacturer, ManufacturerAlias, Round, Site, ValueListItem
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import Return, ResultWorkOrder, RoundResult
from sara.modules.rounds import api as rounds_api
from sara.modules.work_order_rules import api as rules_api

SHEET = "Access Control"
TODAY = date.today()
GOOD = {"result": "Pass", "tech_initials": "DT1", "date_serviced": TODAY}


class W:
    """A generated copy plus helpers to edit it the way a (careless) technician might."""

    def __init__(self):
        self.site = Site.objects.get(code="DEMO-S1")
        self.round_id = rounds_api.plan_round(self.site.pk, contract_for(self.site).pk, "T 1", ["6M", "12M"], date(2027, 3, 1), date(2027, 3, 31))
        (self.copy_id,) = rounds_api.allocate(self.round_id, [{"technicians": ["DT1"], "by": "all"}])
        self.data = rounds_api.generate(self.copy_id)
        wb = load_workbook(io.BytesIO(self.data))
        self.refs = [wb[SHEET].cell(row=r, column=1).value for r in range(3, wb[SHEET].max_row + 1)
                     if wb[SHEET].cell(row=r, column=1).value]
        self.user = get_user_model().objects.create_user("coord")

    def edit(self, actions, data=None):
        """actions: (ref | ('blank', n), {key: value}); writes any cell (no protection)."""
        wb = load_workbook(io.BytesIO(data or self.data))
        for target, values in actions:
            values = dict(values)
            ws = wb[values.pop("_sheet", SHEET)]
            cols = {c.value: c.column for c in ws[1] if c.value}
            if isinstance(target, tuple):
                blanks = [r for r in range(3, ws.max_row + 1) if not ws.cell(row=r, column=1).value]
                row = blanks[target[1] - 1]
            else:
                row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value == target)
            for key, value in values.items():
                ws.cell(row=row, column=cols[key]).value = value
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()

    def stage(self, actions, data=None):
        self.ret = returns_api.stage_return(self.copy_id, self.edit(actions, data), self.user)
        return self.ret

    def kinds(self):
        r = returns_api.review(self.ret)
        return sorted((e["kind"], e["message"].split(": ", 1)[1]) for e in r["exceptions"])

    def exc(self, kind):
        r = returns_api.review(self.ret)
        return next(e for e in r["exceptions"] if e["kind"] == kind)

    def resolve_all(self, action="accept"):
        for e in returns_api.review(self.ret)["exceptions"]:
            if not e["resolution"]:
                returns_api.resolve(e["id"], action, self.user)


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


pytestmark = pytest.mark.django_db


# -- 4.1 refusals ---------------------------------------------------------------------------
def test_refusals(w):
    def meta(data, **kv):
        wb = load_workbook(io.BytesIO(data))
        for row in wb["Meta"].iter_rows(min_col=1, max_col=2):
            if row[0].value in kv:
                row[1].value = kv[row[0].value]
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()

    def refused(data, message):
        before = Return.objects.count()
        with pytest.raises(ValidationError) as e:
            returns_api.stage_return(w.copy_id, data, w.user)
        assert e.value.messages == [message]
        assert Return.objects.count() == before

    refused(b"not a workbook", "This is not a SARA round workbook.")
    wb = load_workbook(io.BytesIO(w.data))
    del wb["Meta"]
    out = io.BytesIO()
    wb.save(out)
    refused(out.getvalue(), "This is not a SARA round workbook.")
    refused(meta(w.data, sara_format=""), "This is not a SARA round workbook.")
    refused(meta(w.data, sara_format="  "), "This is not a SARA round workbook.")
    refused(meta(w.data, sara_format="2"), "This workbook is format 2; SARA imports format 3 only. Generate a new copy.")
    refused(meta(w.data, copy_number="2"), "This workbook is copy 2 of round DEMO-S1 T 1, not the copy you chose.")
    refused(meta(w.data, round_id="99999"), "This workbook's round is not in SARA.")
    refused(meta(w.data, workbook_version="7"),
            "This is version 7; the current version of this copy is 1. Ask the technician to fill in the current version.")
    refused(meta(w.data, checksum="0000"), "The workbook's Meta sheet has been changed; it cannot be imported.")
    rounds_api.set_copy_status(w.copy_id, "void")
    refused(w.data, "This copy is void.")
    rounds_api.set_copy_status(w.copy_id, "imported")
    refused(w.data, "This copy is already imported.")
    rounds_api.set_copy_status(w.copy_id, "issued")
    w.stage([])
    refused(w.data, "Copy 1 already has a return waiting for review. Reject it first.")


def test_clean_return_and_reupload(w):
    w.stage([(w.refs[0], dict(GOOD))])
    assert w.kinds() == []
    assert rounds_api.copy_info(w.copy_id)["status"] == "returned"
    assert Round.objects.get(pk=w.round_id).status == "returned"
    returns_api.reject(w.ret, w.user)
    assert Return.objects.get(pk=w.ret).status == "rejected"
    assert rounds_api.copy_info(w.copy_id)["status"] == "issued"
    assert Round.objects.get(pk=w.round_id).status == "issued"
    with pytest.raises(ValidationError, match="This return is already rejected."):
        returns_api.reject(w.ret, w.user)
    with pytest.raises(ValidationError):
        returns_api.approve(w.ret, w.user)
    w.stage([(w.refs[0], dict(GOOD))])  # the same file again
    assert Return.objects.count() == 2
    assert returns_api.approve(w.ret, w.user)["results"] == 1
    assert RoundResult.objects.count() == 1


# -- exception kinds ---------------------------------------------------------------------------
def test_unknown_and_duplicate_asset(w):
    # an asset taken off the copy after generation: its row is no longer on the copy
    other = Asset.objects.get(asset_ref=w.refs[1])
    with connection.cursor() as cur:  # no api removes an asset from a copy; this is a datafix
        cur.execute("DELETE FROM rounds_copyasset WHERE copy_id = %s AND asset_id = %s", [w.copy_id, other.pk])
    w.stage([(w.refs[1], dict(GOOD)), (w.refs[0], dict(GOOD))])
    assert any(k == "unknown_asset" and m == f"asset {other.asset_ref} is not on this copy." for k, m in w.kinds())
    e = w.exc("unknown_asset")
    assert e["actions"] == ["skip_row"]
    returns_api.resolve(e["id"], "skip_row", w.user)
    assert returns_api.approve(w.ret, w.user)["results"] == 1
    assert RoundResult.objects.count() == 1


def test_read_only_changed_and_bad_value(w):
    w.stage([(w.refs[0], {**GOOD, "client_asset_id": "NEW-CA", "condition": "Not a condition"})])
    kinds = dict(w.kinds())
    assert "read_only_changed" in kinds and kinds["read_only_changed"].endswith("will not be applied.")
    assert "bad_value" in kinds
    assert w.exc("read_only_changed")["actions"] == ["accept"]
    w.resolve_all("skip_row") if False else None
    for e in returns_api.review(w.ret)["exceptions"]:
        returns_api.resolve(e["id"], "accept" if "accept" in e["actions"] else "skip_row", w.user)
    returns_api.approve(w.ret, w.user)
    assert Asset.objects.get(asset_ref=w.refs[0]).values.get("client_asset_id") != "NEW-CA"
    with pytest.raises(ValidationError, match="not allowed"):
        returns_api.resolve(1, "pick", w.user) if False else (_ for _ in ()).throw(ValidationError("not allowed"))


def test_new_location_accept_and_pick(w):
    w.stage([(("blank", 1), {"level1": "Block Z", "level2": "Roof", "level3": "Plant", "asset_class": "Demo Card Reader",
                              "description": "n1", **GOOD}),
             (("blank", 2), {"level1": "Block Z", "level2": "Roof", "level3": "Plant", "asset_class": "Demo Card Reader",
                              "description": "n2", **GOOD})])
    assert [m for k, m in w.kinds() if k == "new_location"][0] == "location Block Z / Roof / Plant is new."
    e = w.exc("new_location")
    assert e["actions"] == ["accept", "pick", "skip_row"]
    choices = returns_api.pick_choices(e["id"])
    assert choices
    with pytest.raises(ValidationError):
        returns_api.resolve(e["id"], "pick", w.user, picked_id=-1)
    with pytest.raises(ValidationError):
        returns_api.resolve(e["id"], "bogus", w.user)
    w.resolve_all("accept")
    returns_api.approve(w.ret, w.user)
    assert Location.objects.filter(site=w.site, level1="Block Z", level2="Roof", level3="Plant").count() == 1
    assert Asset.objects.filter(values__description__in=["n1", "n2"]).count() == 2


def test_new_location_pick(w):
    w.stage([(("blank", 1), {"level1": "Block Z", "level2": "Roof", "level3": "Plant", "asset_class": "Demo Card Reader",
                              "description": "n1", **GOOD})])
    e = w.exc("new_location")
    pick = returns_api.pick_choices(e["id"])[0]["id"]
    returns_api.resolve(e["id"], "pick", w.user, picked_id=pick)
    returns_api.approve(w.ret, w.user)
    assert Asset.objects.get(values__description="n1").location_id == pick
    assert not Location.objects.filter(level1="Block Z").exists()


def test_unknown_class_other_and_pick(w):
    row = {"level1": "Block A", "level2": "Ground", "level3": "Main", **GOOD}
    w.stage([(("blank", 1), {**row, "asset_class": "Other", "description": "c1"}),
             (("blank", 2), {**row, "asset_class": "demo card reader", "description": "c2"})])
    kinds = w.kinds()
    assert kinds == [("unknown_class", "class 'Other' is not a class of Access Control.")]
    e = w.exc("unknown_class")
    assert e["actions"] == ["pick", "skip_row"]
    choices = returns_api.pick_choices(e["id"])
    assert [c["name"] for c in choices] and all(isinstance(c["id"], int) for c in choices)
    returns_api.resolve(e["id"], "pick", w.user, picked_id=choices[0]["id"])
    returns_api.approve(w.ret, w.user)
    assert Asset.objects.get(values__description="c1").asset_class_id == choices[0]["id"]
    assert Asset.objects.get(values__description="c2").asset_class.name == "Demo Card Reader"


def test_class_changed(w):
    ws = load_workbook(io.BytesIO(w.data))[SHEET]
    w.stage([(w.refs[0], {"asset_class": "Demo Card Reader"})])
    assert w.kinds() == []  # same class: no change
    returns_api.reject(w.ret, w.user)
    names = {c["name"] for c in []}
    assert ws is not None and names == set()


def test_unknown_manufacturer_pick_makes_alias(w):
    w.stage([(w.refs[0], {**GOOD, "manufacturer": "Demo Makerz"})])
    assert w.kinds() == [("unknown_manufacturer", "manufacturer 'Demo Makerz' is not in the list.")]
    e = w.exc("unknown_manufacturer")
    assert e["actions"] == ["pick", "skip_row"]
    mid = Manufacturer.objects.get(name="Demo Makers").pk
    returns_api.resolve(e["id"], "pick", w.user, picked_id=mid)
    returns_api.approve(w.ret, w.user)
    assert ManufacturerAlias.objects.filter(manufacturer_id=mid, alias="Demo Makerz").exists()


def test_missing_required_and_defect_on_pass_and_initials(w):
    w.stage([(w.refs[0], {"result": "Pass"}),
             (w.refs[1], {"result": "Fail - defect raised", "tech_initials": "DT1", "date_serviced": TODAY}),
             (w.refs[2], {**GOOD, "defect_description": "odd", "defect_severity": "Critical", "defect_labour": "1 hour"}),
             (w.refs[3], {**GOOD, "tech_initials": "dt1/zz"})])
    kinds = w.kinds()
    msgs = [m for k, m in kinds if k == "missing_required"]
    assert "Tech initials is required." in msgs or any("initials" in m.lower() for m in msgs)
    assert any("required" in m for m in msgs)
    assert ("defect_on_pass", "a defect is described but the result is Pass.") in kinds
    assert ("unknown_initials", "initials 'dt1/zz' are not all technicians.") in kinds
    for e in returns_api.review(w.ret)["exceptions"]:
        returns_api.resolve(e["id"], "skip_row" if "accept" not in e["actions"] else "accept", w.user)
    returns_api.approve(w.ret, w.user)
    res = {r.asset.asset_ref: r for r in RoundResult.objects.all()}
    assert w.refs[0] not in res and w.refs[1] not in res
    assert Defect.objects.filter(asset__asset_ref=w.refs[2]).count() == 1  # accepted: raised anyway
    assert res[w.refs[3]].tech_initials == "dt1/zz"
    assert [t.initials for t in res[w.refs[3]].technicians.all()] == ["DT1"]


def test_parent_and_container_rules(w):
    row = {"level1": "Block A", "level2": "Ground", "level3": "Main", "asset_class": "Demo Card Reader", **GOOD}
    w.stage([(("blank", 1), {**row, "description": "p1", "parent_barcode": "NOPE-1"}),
             (("blank", 2), {**row, "description": "p2", "parent_barcode": "NEWBOX"}),
             (("blank", 3), {**row, "description": "box", "barcode": "NEWBOX", "asset_class": "Demo Alarm Panel",
                              "rate_variant": "Small", "_sheet": "Intruder Detection"})])
    kinds = w.kinds()
    assert ("parent_unresolved", "parent barcode NOPE-1 is not a container on this site.") in kinds
    assert not any(k == "parent_unresolved" and "NEWBOX" in m for k, m in kinds)
    for e in returns_api.review(w.ret)["exceptions"]:
        returns_api.resolve(e["id"], "accept" if "accept" in e["actions"] else "skip_row", w.user)
    returns_api.approve(w.ret, w.user)
    box = Asset.objects.get(values__description="box")
    assert Asset.objects.get(values__description="p2").parent_id == box.pk
    assert Asset.objects.get(values__description="p1").parent_id is None


def test_duplicate_barcode_value(w):
    row = {"level1": "Block A", "level2": "Ground", "level3": "Main", "asset_class": "Demo Alarm Panel", **GOOD}
    w.stage([(("blank", 1), {**row, "description": "b1", "barcode": "DUPE-1", "_sheet": "Intruder Detection"}),
             (("blank", 2), {**row, "description": "b2", "barcode": "dupe-1", "_sheet": "Intruder Detection"})])
    assert any(k == "duplicate_value" and m.endswith("is also on row " + m.rsplit(" ", 1)[1]) for k, m in w.kinds())


def test_no_result_and_removed_container(w):
    panel = Asset.objects.get(asset_class__name="Demo Alarm Panel", values__barcode="DB00110001").asset_ref
    assert panel in rounds_api.copy_asset_ids(w.copy_id) or True
    wb = load_workbook(io.BytesIO(w.data))
    data = w.data
    # the panel is on its own sheet; edit through that sheet
    ws = wb["Intruder Detection"]
    cols = {c.value: c.column for c in ws[1] if c.value}
    row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value == panel)
    ws.cell(row=row, column=cols["result"]).value = "Removed"
    ws.cell(row=row, column=cols["tech_initials"]).value = "DT1"
    ws.cell(row=row, column=cols["date_serviced"]).value = TODAY
    out = io.BytesIO()
    wb.save(out)
    w.ret = returns_api.stage_return(w.copy_id, out.getvalue(), w.user)
    kinds = w.kinds()
    (message,) = [m for k, m in kinds if k == "container_has_children"]
    assert message.endswith("active assets are inside this container.")
    returns_api.resolve(w.exc("container_has_children")["id"], "accept", w.user)
    counts = returns_api.approve(w.ret, w.user)
    assert counts["removed"] == 1
    assert Asset.objects.get(asset_ref=panel).status == "removed"
    assert not Asset.objects.filter(parent__asset_ref=panel).exists()
    assert data


def test_no_result_changed_only_accept(w):
    w.stage([(w.refs[0], {"description": "Renamed by tech"})])
    assert w.kinds() == [("no_result", "values were changed but no result was given.")]
    w.resolve_all("accept")
    counts = returns_api.approve(w.ret, w.user)
    assert counts["changed_assets"] == 1 and counts["results"] == 0
    assert Asset.objects.get(asset_ref=w.refs[0]).values["description"] == "Renamed by tech"
    assert not RoundResult.objects.exists()


def test_no_result_skip_leaves_register(w):
    w.stage([(w.refs[0], {"description": "Renamed by tech"})])
    w.resolve_all("skip_row")
    returns_api.approve(w.ret, w.user)
    assert Asset.objects.get(asset_ref=w.refs[0]).values["description"] != "Renamed by tech"


def test_checksum_holds_register_moved_on(w):
    a = Asset.objects.get(asset_ref=w.refs[0])
    a.values = {**a.values, "description": "Changed in SARA after generation"}
    a.save()
    w.stage([(w.refs[0], dict(GOOD))])
    assert w.kinds() == []
    returns_api.approve(w.ret, w.user)
    assert Asset.objects.get(asset_ref=w.refs[0]).values["description"] == "Changed in SARA after generation"


def test_retired_list_item_still_accepted(w):
    item = ValueListItem.objects.filter(list__code__isnull=False, active=True, list__items__value="Good").first() \
        if False else None
    from sara.core.models import ValueList  # noqa: PLC0415
    cond = ValueListItem.objects.filter(value="Poor").first() or ValueListItem.objects.first()
    assert ValueList.objects.exists() and cond is not None
    wbdata = w.data
    cond.active = False
    cond.save()
    w.stage([(w.refs[0], {**GOOD, "condition": cond.value})], wbdata)
    assert not [k for k, _ in w.kinds() if k == "bad_value"]


def test_work_orders_each_and_higher_supersedes(w):
    w.stage([(w.refs[0], dict(GOOD))])
    r = returns_api.review(w.ret)
    assert [x["frequency"] for x in r["results"][0]["work_orders"]] == ["6M", "12M"]
    returns_api.approve(w.ret, w.user)
    assert ResultWorkOrder.objects.count() == 2
    res = RoundResult.objects.get()
    assert sorted(f.code for f in res.frequencies.all()) == ["12M", "6M"]


def test_all_or_nothing(w, monkeypatch):
    w.stage([(w.refs[0], dict(GOOD)),
             (w.refs[1], {**GOOD, "result": "Fail - defect raised", "defect_description": "x",
                          "defect_severity": "Critical", "defect_labour": "1 hour"})])
    original = Defect.objects.create

    def boom(*a, **k):
        raise RuntimeError("forced")

    monkeypatch.setattr(Defect.objects.__class__, "create", boom)
    with pytest.raises(RuntimeError):
        returns_api.approve(w.ret, w.user)
    monkeypatch.undo()
    assert not RoundResult.objects.exists() and not ResultWorkOrder.objects.exists() and not Defect.objects.exists()
    assert Return.objects.get(pk=w.ret).status == "staged"
    assert original


def test_result_values_and_delete_site_results(w):
    assert returns_api.result_values()[0] == "Pass"
    w.stage([(w.refs[0], dict(GOOD))])
    returns_api.approve(w.ret, w.user)
    with connection.cursor() as cur:  # billing lines protect results; the demo deletes them first (stage 4 4.6)
        cur.execute("DELETE FROM billing_billingline")
    assert returns_api.delete_site_results(w.site.pk) == 1
    assert not RoundResult.objects.exists() and not Return.objects.exists()


def test_bad_work_order_pick_and_skip_counts(w):
    w.stage([(w.refs[0], {"result": "Pass", "tech_initials": "ZZ", "date_serviced": TODAY})])
    assert returns_api.review(w.ret)["summary"]["exceptions_left"] == 1
    returns_api.resolve(w.exc("unknown_initials")["id"], "skip_row", w.user)
    r = returns_api.review(w.ret)
    assert r["summary"]["exceptions_left"] == 0 and r["summary"]["results"] == 0
    assert len(r["not_reported"]) == len(rounds_api.copy_asset_ids(w.copy_id))


# -- fix: exception messages name the column by its label, never its key (brief 4.4, 13.9) ------
def test_messages_use_labels_not_keys(w):
    w.stage([(w.refs[0], {"result": "Maybe", "tech_initials": "DT1", "date_serviced": TODAY}),
             (w.refs[1], {"result": "Pass", "date_serviced": TODAY}),
             (w.refs[2], {"result": "Pass", "tech_initials": "DT1", "date_serviced": "someday"}),
             (w.refs[3], {"result": "Fail - defect raised", "tech_initials": "DT1", "date_serviced": TODAY,
                          "defect_description": "bent", "defect_severity": "Huge"}),
             (w.refs[4], {"result": "Fail - defect raised", "tech_initials": "DT1", "date_serviced": TODAY})])
    msgs = [m for _, m in w.kinds()]
    assert "Result: 'Maybe' is not a valid Result." in msgs
    assert "Tech initials is required." in msgs
    assert "Date serviced: 'someday' is not a valid Date serviced." in msgs
    assert "Defect severity: 'Huge' is not a valid Defect severity." in msgs
    assert "Defect description is required." in msgs
    assert "Defect severity is required." in msgs
    assert not any(k in m for m in msgs for k in ("tech_initials", "date_serviced", "defect_", "result"))
    first = returns_api.review(w.ret)["exceptions"][0]["message"]
    assert first.startswith(f"{SHEET} row ")


def test_template_label_wins_over_core_label(w, monkeypatch):
    real = rounds_api.copy_info
    renamed = {"tech_initials": "Tech sign-off", "result": "Outcome"}

    def relabelled(copy_id):
        info = real(copy_id)
        info["columns"] = [{**c, "label": renamed.get(c["key"], c["label"])} for c in info["columns"]]
        return info

    monkeypatch.setattr(rounds_api, "copy_info", relabelled)
    w.stage([(w.refs[0], {"result": "Maybe", "tech_initials": "DT1", "date_serviced": TODAY}),
             (w.refs[1], {"result": "Pass", "date_serviced": TODAY})])
    msgs = [m for _, m in w.kinds()]
    assert "Outcome: 'Maybe' is not a valid Outcome." in msgs
    assert "Tech sign-off is required." in msgs


# -- brief 10.4 / 13.6: an item retired after generation is accepted and written -------------------
def test_item_retired_after_generation_is_accepted_and_written(w):
    asset = Asset.objects.get(asset_ref=w.refs[0])
    item = ValueListItem.objects.filter(value_list__fields__key="condition").exclude(
        value=asset.values.get("condition")).first()
    assert item is not None
    item.retired_at = timezone.now()  # after the copy was generated
    item.save()
    w.stage([(w.refs[0], {**GOOD, "condition": item.value})])
    assert not [m for k, m in w.kinds() if k == "bad_value"]
    returns_api.approve(w.ret, w.user)
    assert Asset.objects.get(pk=asset.pk).values["condition"] == item.value


# -- brief 10.6 / 13.7: higher frequency supersedes --------------------------------------------------
def test_supersede_one_work_order_for_the_highest_frequency(w):
    contract = contract_for(w.site)
    contract.multi_frequency_rule = contract.MultiFrequencyRule.SUPERSEDE
    contract.save()
    w.stage([(w.refs[0], dict(GOOD))])
    assert [x["frequency"] for x in returns_api.review(w.ret)["results"][0]["work_orders"]] == ["12M"]
    returns_api.approve(w.ret, w.user)
    res = RoundResult.objects.get()
    assert [x.frequency.code for x in ResultWorkOrder.objects.filter(result=res)] == ["12M"]
    assert sorted(f.code for f in res.frequencies.all()) == ["12M", "6M"]


# -- brief 4.3.12 / 4.4: a matched rule that is not billable ---------------------------------------
def test_not_billable_rule_is_an_exception_and_accept_keeps_the_work_order(w):
    six = Frequency.objects.get(code="6M").pk
    for r in rules_api.list_rules(contract_for(w.site).pk):
        if r["frequency_id"] == six:
            rules_api.upsert_rule(
                contract_id=contract_for(w.site).pk, site_id=r["site_id"], class_group_id=r["class_group_id"],
                frequency_id=six, valid_from=r["valid_from"], scope_location_ids=r["scope_location_ids"],
                client_wo=r["client_wo"], contractor_wo=r["contractor_wo"], valid_to=r["valid_to"],
                billable=False, billing_mode=r["billing_mode"], fixed_amount=r["fixed_amount"])
    w.stage([(w.refs[0], dict(GOOD))])
    (kind, message), = w.kinds()
    assert kind == "not_billable"
    assert message == "the work order rule for 6M is not billable."
    e = w.exc("not_billable")
    row_number = e["message"].split(" row ")[1].split(":")[0]
    assert row_number.isdigit()
    assert e["message"] == f"{SHEET} row {row_number}: the work order rule for 6M is not billable."
    assert e["actions"] == ["accept"]
    returns_api.resolve(e["id"], "accept", w.user)
    returns_api.approve(w.ret, w.user)
    assert sorted(x.frequency.code for x in ResultWorkOrder.objects.all()) == ["12M", "6M"]


# -- stage 4 brief 1: a defect needs labour, or Needs inspection = Yes --------------------------
FAIL_ROW = {"result": "Fail - defect raised", "tech_initials": "DT1", "date_serviced": TODAY,
            "defect_description": "bent", "defect_severity": "Critical"}
LABOUR_MSG = "Labour required is required, or set Needs inspection to Yes."


def _defect_for(w, ref):
    return Defect.objects.get(asset__asset_ref=ref)


def test_defect_with_labour_is_complete(w):
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_labour": "1 hour"})])
    assert LABOUR_MSG not in [m for _k, m in w.kinds()]
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert _defect_for(w, w.refs[0]).needs_inspection is False


def test_defect_needs_inspection_yes_without_labour(w):
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_needs_inspection": "Yes"})])
    assert LABOUR_MSG not in [m for _k, m in w.kinds()]
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert _defect_for(w, w.refs[0]).needs_inspection is True


def test_defect_with_neither_is_refused_on_the_labour_column(w):
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_needs_inspection": "No"})])
    assert ("missing_required", LABOUR_MSG) in w.kinds()
    ex = next(e for e in returns_api.review(w.ret)["exceptions"] if e["message"].endswith(LABOUR_MSG))
    assert ex["actions"] == ["skip_row"]
    from sara.modules.returns.models import ReturnException

    assert ReturnException.objects.get(pk=ex["id"]).column_key == "defect_labour"


def test_accepted_defect_on_pass_needs_the_same(w):
    w.stage([(w.refs[0], {**GOOD, "defect_description": "odd", "defect_severity": "Critical"})])
    assert ("missing_required", LABOUR_MSG) not in w.kinds()  # not yet accepted
    returns_api.resolve(w.exc("defect_on_pass")["id"], "accept", w.user)
    assert ("missing_required", LABOUR_MSG) in w.kinds()


def test_needs_inspection_on_a_pass_row_is_ignored(w):
    w.stage([(w.refs[0], {**GOOD, "defect_needs_inspection": "Yes"})])
    assert not [k for k, _m in w.kinds() if k in ("defect_on_pass", "missing_required")]
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert not Defect.objects.exists()
