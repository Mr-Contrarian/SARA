"""Stage 4a2, planted-defect sweep (10d): behaviour of one site serving two contracts of one client.

World: one client, one site, contract A (GST exclusive) and contract B (GST inclusive), each with its own severity scale,
rates and rules. A has a Fire 6M rule, B a Fire 12M rule (different frequencies, so the overlap check lets both stand).
"""
import io
from datetime import date
from decimal import Decimal
from html import unescape
from html.parser import HTMLParser

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from openpyxl import load_workbook

from sara.core.models import (
    AssetClass, ClassGroup, Contract, Defect, Frequency, Location, Round, SeverityLevel, SeverityScale,
    Technician,
)
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.billing import api as billing_api
from sara.modules.billing.models import BillingLine
from sara.modules.pricing import api as pricing_api
from sara.modules.pricing.models import RateLine
from sara.modules.reports import data
from sara.modules.reports.excel import cell_text
from sara.modules.returns import api as returns_api
from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.models import SheetTemplate, TemplateField
from sara.modules.work_order_rules import api as rules_api
from sara.modules.work_order_rules.models import WorkOrderRule

pytestmark = pytest.mark.django_db

START, END = date(2027, 3, 1), date(2027, 3, 31)
PRESET = "Critical / Safety /"


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def _scale(contract):
    preset = SeverityScale.objects.get(is_preset=True, name__startswith=PRESET)
    scale = SeverityScale.objects.create(name=f"{contract.name} scale", contract=contract, source_preset=preset)
    for lv in preset.levels.all():
        SeverityLevel.objects.create(scale=scale, rank=lv.rank, name=lv.name, description=lv.description,
                                     target_response_hours=lv.target_response_hours, colour=lv.colour)
    return scale


def _rule(contract, site, group, freq, **kw):
    return rules_api.upsert_rule(
        contract_id=contract.pk, site_id=site.pk, class_group_id=group.pk, frequency_id=Frequency.objects.get(code=freq).pk,
        valid_from=date(2026, 1, 1), **kw)


class World:
    """Fire assets in B1 (two) and B2 (one); a CCTV asset in B1 and one in B2."""

    def __init__(self, rules=True):
        self.a = make_contract()
        self.a.name, self.a.gst_setting = "Alpha contract", Contract.Gst.EXCLUSIVE
        self.a.save()
        self.b = Contract.objects.create(
            client=self.a.client, name="Bravo contract", number="N-B", start_date=date(2026, 1, 1),
            gst_setting=Contract.Gst.INCLUSIVE)
        self.site = make_site(self.a)
        Technician.objects.get_or_create(initials="T1", defaults={"name": "Tee"})
        self.fire = ClassGroup.objects.get(name="Fire")
        self.cctv = ClassGroup.objects.get(name="CCTV")
        self.fire_class = AssetClass.objects.get_or_create(group=self.fire, name="4a2 Fire panel")[0]
        self.cctv_class = AssetClass.objects.get_or_create(group=self.cctv, name="4a2 Camera")[0]
        self.b1 = Location.objects.get_or_create(site=self.site, level1="B1")[0]
        self.b2 = Location.objects.get_or_create(site=self.site, level1="B2")[0]
        self.fire_assets = [make_asset(self.site, asset_class=self.fire_class, location=loc) for loc in (self.b1, self.b1, self.b2)]
        self.cctv_assets = [make_asset(self.site, asset_class=self.cctv_class, location=loc) for loc in (self.b1, self.b2)]
        for contract in (self.a, self.b):
            _scale(contract)
        # A prices Fire 6M at 100.00 (and 12M at 150.00 with no rule); B prices Fire 12M at 200.00 (and 6M at 70.00).
        for contract, prices in ((self.a, {"6M": "100.00", "12M": "150.00"}), (self.b, {"12M": "200.00", "6M": "70.00"})):
            for code, price in prices.items():
                pricing_api.set_rate_line(
                    contract_id=contract.pk, kind="service", asset_class_id=self.fire_class.pk,
                    frequency_id=Frequency.objects.get(code=code).pk, unit_price=Decimal(price))
        if rules:
            self.rule_a = _rule(self.a, self.site, self.fire, "6M", client_wo="A-FIRE-6M")
            self.rule_b = _rule(self.b, self.site, self.fire, "12M", client_wo="B-FIRE-12M")
        self.user = get_user_model().objects.create_user("coord")
        self.user.groups.add(Group.objects.get(name="Coordinator"))

    def service_round(self, contract, label="2027-H1", **template_edits):
        """Plan, issue, fill (every row Pass), return and approve one round of the contract; returns (round id, workbook)."""
        rid = rounds_api.plan_round(self.site.pk, contract.pk, label, ["6M", "12M"], START, END)
        (cid,) = rounds_api.allocate(rid, [{"technicians": ["T1"], "by": "all"}])
        original = rounds_api.generate(cid)
        wb = load_workbook(io.BytesIO(original))
        for ws in wb.worksheets:
            keys = {c.value: c.column for c in ws[1] if c.value}
            if "result" not in keys:
                continue
            for r in range(3, ws.max_row + 1):
                if ws.cell(row=r, column=1).value:
                    ws.cell(row=r, column=keys["result"]).value = "Pass"
                    ws.cell(row=r, column=keys["tech_initials"]).value = "T1"
                    ws.cell(row=r, column=keys["date_serviced"]).value = date.today()
        out = io.BytesIO()
        wb.save(out)
        ret = returns_api.stage_return(cid, out.getvalue(), self.user)
        for e in returns_api.review(ret)["exceptions"]:
            if not e["resolution"]:
                returns_api.resolve(e["id"], "accept", self.user)
        returns_api.approve(ret, self.user)
        return rid, original


# -- 1. matching with contract_id -----------------------------------------------------------------------------------
def test_matching_with_contract_id_returns_only_that_contracts_rules():
    w = World()
    f6, f12 = Frequency.objects.get(code="6M"), Frequency.objects.get(code="12M")
    on = date(2027, 3, 1)
    cls, loc = w.fire_class.pk, w.b1.pk
    for fn_args in ((w.site.pk, cls, f6.pk, loc, on), (w.site.pk, cls, f12.pk, loc, on)):
        both = rules_api.rules_matching(*fn_args)
        assert both == [w.rule_a] or both == [w.rule_b]  # no contract: whichever contract owns that frequency
    assert rules_api.rules_matching(w.site.pk, cls, f6.pk, loc, on, contract_id=w.a.pk) == [w.rule_a]
    assert rules_api.rules_matching(w.site.pk, cls, f12.pk, loc, on, contract_id=w.a.pk) == []
    assert rules_api.rules_matching(w.site.pk, cls, f12.pk, loc, on, contract_id=w.b.pk) == [w.rule_b]
    assert rules_api.rules_matching(w.site.pk, cls, f6.pk, loc, on, contract_id=w.b.pk) == []
    levels = ("B1",)
    assert rules_api.rules_matching_levels(w.site.pk, cls, f6.pk, levels, on, contract_id=w.a.pk) == [w.rule_a]
    assert rules_api.rules_matching_levels(w.site.pk, cls, f12.pk, levels, on, contract_id=w.a.pk) == []
    assert rules_api.rules_matching_levels(w.site.pk, cls, f12.pk, levels, on, contract_id=w.b.pk) == [w.rule_b]
    assert rules_api.rules_matching_levels(w.site.pk, cls, f6.pk, levels, on, contract_id=w.b.pk) == []
    # without a contract the Asset Register view: every contract's rule
    assert rules_api.rules_matching_levels(w.site.pk, cls, f6.pk, levels, on) == [w.rule_a]
    assert rules_api.rules_matching_levels(w.site.pk, cls, f12.pk, levels, on) == [w.rule_b]


def test_matching_same_frequency_at_two_contracts_is_told_apart_by_contract_id():
    """Two contracts with a rule for the same frequency (other class groups here) each see only their own."""
    w = World()
    f6 = Frequency.objects.get(code="6M")
    rule_cctv_b = _rule(w.b, w.site, w.cctv, "6M", client_wo="B-CCTV-6M")
    args = (w.site.pk, w.fire_class.pk, f6.pk, w.b1.pk, date(2027, 3, 1))
    assert rules_api.rules_matching(*args, contract_id=w.b.pk) == []
    assert rules_api.rules_matching(*args, contract_id=w.a.pk) == [w.rule_a]
    cctv_args = (w.site.pk, w.cctv_class.pk, f6.pk, w.b1.pk, date(2027, 3, 1))
    assert rules_api.rules_matching(*cctv_args, contract_id=w.a.pk) == []
    assert rules_api.rules_matching(*cctv_args, contract_id=w.b.pk) == [rule_cctv_b]


def test_asset_work_orders_with_contract_id_returns_only_that_contracts_rules():
    w = World()
    f6, f12 = Frequency.objects.get(code="6M"), Frequency.objects.get(code="12M")
    items = [(a.pk, a.asset_class_id, a.location_id) for a in w.fire_assets]
    args = (w.site.pk, items, [f6.pk, f12.pk], date(2027, 3, 1))
    for_a = rules_api.asset_work_orders(*args, contract_id=w.a.pk)
    for_b = rules_api.asset_work_orders(*args, contract_id=w.b.pk)
    for_all = rules_api.asset_work_orders(*args)
    for asset_id, *_ in items:
        assert [(x["rule_id"], x["frequency_code"]) for x in for_a[asset_id]] == [(w.rule_a, "6M")]
        assert [(x["rule_id"], x["frequency_code"]) for x in for_b[asset_id]] == [(w.rule_b, "12M")]
        assert [x["rule_id"] for x in for_all[asset_id]] == [w.rule_a, w.rule_b]


def test_a_round_links_results_and_billing_only_to_its_own_contracts_rule_and_rates():
    w = World()
    rid_a, _ = w.service_round(w.a)
    rid_b, _ = w.service_round(w.b, "2027-H1")
    for rid, contract, rule, code, price in ((rid_a, w.a, w.rule_a, "6M", "100.00"), (rid_b, w.b, w.rule_b, "12M", "200.00")):
        results = returns_api.round_results(rid)
        assert len(results) == len(w.fire_assets)
        assert {x["rule_id"] for r in results for x in r["work_orders"]} == {rule}
        lines = BillingLine.objects.filter(round_id=rid)
        assert lines.count() == len(w.fire_assets)
        assert {x.work_order_rule_id for x in lines} == {rule}
        assert {x.frequency_code for x in lines} == {code}
        assert {x.rate_line.contract_id for x in lines} == {contract.pk}
        assert {x.unit_price for x in lines} == {Decimal(price)}
        assert {x.contract_number for x in lines} == {contract.number}
    # the other contract's rate lines (A 12M 150.00, B 6M 70.00) are never used
    used = set(BillingLine.objects.values_list("rate_line_id", flat=True))
    unused = set(RateLine.objects.filter(unit_price__in=[Decimal("150.00"), Decimal("70.00")]).values_list("pk", flat=True))
    assert unused and not used & unused


# -- 2. upsert_rule across contracts --------------------------------------------------------------------------------
def test_upsert_rule_for_another_contract_never_updates_the_first_contracts_rule():
    w = World(rules=False)
    f12 = Frequency.objects.get(code="12M")
    rule_b = rules_api.upsert_rule(
        contract_id=w.b.pk, site_id=w.site.pk, class_group_id=w.fire.pk, frequency_id=f12.pk, valid_from=date(2026, 1, 1),
        scope_location_ids=[w.b1.pk], client_wo="B-WO", contractor_wo="B-K", billable=True, billing_mode="per_asset")

    def snapshot():
        r = WorkOrderRule.objects.get(pk=rule_b)
        return (r.contract_id, r.client_wo, r.contractor_wo, r.billable, r.billing_mode, r.fixed_amount, r.valid_to,
                sorted(r.scope_locations.values_list("pk", flat=True)), r.updated_at)

    before = snapshot()
    with pytest.raises(ValidationError, match="Bravo contract"):
        rules_api.upsert_rule(
            contract_id=w.a.pk, site_id=w.site.pk, class_group_id=w.fire.pk, frequency_id=f12.pk,
            valid_from=date(2026, 1, 1), scope_location_ids=[w.b1.pk], client_wo="A-WO", contractor_wo="A-K",
            billable=False, billing_mode="fixed_per_round", fixed_amount=Decimal("5.00"), valid_to=date(2026, 12, 31))
    assert snapshot() == before
    assert list(WorkOrderRule.objects.values_list("pk", flat=True)) == [rule_b]
    assert rules_api.list_rules(w.a.pk) == []


# -- 3, 7, 8, 9. the Defect Report through the view ----------------------------------------------------------------
class Defects(World):
    """Five defects: D1 (A, Fire, B1, rank 1), D2 (B, CCTV, B2, rank 3), D3 (A, CCTV, B1, rank 2), D4 (B, Fire, B2, rank 2),
    D5 (A, Fire, B1, rank 1, closed)."""

    def __init__(self):
        super().__init__()
        self.round_a = Round.objects.get(pk=rounds_api.plan_round(self.site.pk, self.a.pk, "R-A", ["6M"], START, END))
        self.round_b = Round.objects.get(pk=rounds_api.plan_round(self.site.pk, self.b.pk, "R-B", ["12M"], START, END))

        def make(name, rnd, asset, rank, status="open"):
            level = rnd.contract.severity_scale.levels.get(rank=rank)
            return Defect.objects.create(asset=asset, round=rnd, description=name, severity=level, status=status)

        self.d1 = make("D1 alpha fire b1", self.round_a, self.fire_assets[0], 1)
        self.d2 = make("D2 bravo cctv b2", self.round_b, self.cctv_assets[1], 3)
        self.d3 = make("D3 alpha cctv b1", self.round_a, self.cctv_assets[0], 2)
        self.d4 = make("D4 bravo fire b2", self.round_b, self.fire_assets[2], 2)
        self.d5 = make("D5 alpha closed", self.round_a, self.fire_assets[1], 1, status="closed")

    def login(self, client):
        client.force_login(self.user)


class _Table(HTMLParser):
    """The report page's tables: [{"head": [...], "rows": [[...]]}]; `selected` lists the selected <option> values."""

    def __init__(self):
        super().__init__()
        self.tables, self.selected = [], []
        self._cell = self._row = self._in = self._select = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.tables.append({"head": [], "rows": []})
        elif tag == "tr":
            self._row, self._in = [], None
        elif tag in ("th", "td"):
            self._cell, self._in = [], tag
        elif tag == "select":
            self._select = a.get("name")
        elif tag == "option" and "selected" in a:
            self.selected.append((self._select, a.get("value", "")))

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("th", "td") and self._cell is not None:
            text = unescape("".join(self._cell)).strip()
            self._row.append(text)
            self._cell = None
        elif tag == "tr" and self._row is not None and self.tables:
            self.tables[-1]["head" if self._in == "th" else "rows"].append(self._row)
            self._row = None


def parse(response):
    p = _Table()
    p.feed(response.content.decode())
    return p


def page_rows(response):
    (table,) = parse(response).tables
    return table["head"][0], [r for r in table["rows"] if r != ["Nothing to show."]]


def _norm(value):
    if value is None:
        return ""
    if hasattr(value, "date"):
        return value.date().isoformat()
    return cell_text(value) if isinstance(value, (date, Decimal)) else str(value)


def xlsx_rows(response):
    """(header, data rows) of the first section of a Defect Report workbook, as text."""
    assert response.status_code == 200 and "spreadsheetml" in response["Content-Type"]
    ws = load_workbook(io.BytesIO(response.content)).active
    rows = [[_norm(c) for c in row] for row in ws.iter_rows(values_only=True)]
    start = next(i for i, r in enumerate(rows) if r and r[0] == "Priority")
    out = []
    for r in rows[start + 1:]:
        if not any(r):
            break
        out.append(r)
    return rows[start], out


def descriptions(rows, header):
    i = header.index("Description")
    return {r[i] for r in rows}


def test_defect_report_defaults_to_open_quoted_approved_with_no_status_in_the_query(client):
    w = Defects()
    w.login(client)
    plain = client.get("/reports/defects/")
    assert plain.status_code == 200 and ("status", "open,quoted,approved") in parse(plain).selected
    for url in (f"/reports/defects/?site={w.site.pk}", f"/reports/defects/?view=customer&site={w.site.pk}"):
        page = client.get(url)
        head, rows = page_rows(page)
        shown = descriptions(rows, head)
        assert shown == {"D1 alpha fire b1", "D2 bravo cctv b2", "D3 alpha cctv b1", "D4 bravo fire b2"}
        assert "D5 alpha closed" not in shown and ("status", "open,quoted,approved") in parse(page).selected
        assert descriptions(*reversed(xlsx_rows(client.get(url + "&export=xlsx")))) == shown
    # the Status filter chosen explicitly: Closed lists the closed one only; All (the empty choice) lists everything
    head, rows = page_rows(client.get(f"/reports/defects/?site={w.site.pk}&status=closed"))
    assert descriptions(rows, head) == {"D5 alpha closed"}
    head, rows = page_rows(client.get(f"/reports/defects/?site={w.site.pk}&status="))
    assert len(rows) == 5 and "D5 alpha closed" in descriptions(rows, head)
    # the data builder agrees: its own default is open, and the empty status means all
    assert len(data.defects(w.site.pk)["sections"][0]["rows"]) == 4
    assert len(data.defects(w.site.pk, status="")["sections"][0]["rows"]) == 5


def test_defect_report_building_filter_through_the_view(client):
    w = Defects()
    w.login(client)
    page = client.get(f"/reports/defects/?site={w.site.pk}")
    assert {"B1", "B2"} <= set(Location.objects.filter(site=w.site).values_list("level1", flat=True))
    assert b'<option value="B1"' in page.content and b'<option value="B2"' in page.content
    head, rows = page_rows(client.get(f"/reports/defects/?site={w.site.pk}&building=B1"))
    assert descriptions(rows, head) == {"D1 alpha fire b1", "D3 alpha cctv b1"}
    assert all("B1" in r[head.index("Location")] and "B2" not in r[head.index("Location")] for r in rows)
    head, rows = page_rows(client.get(f"/reports/defects/?site={w.site.pk}&building=B2"))
    assert descriptions(rows, head) == {"D2 bravo cctv b2", "D4 bravo fire b2"}
    # a building that does not exist lists nothing
    assert page_rows(client.get(f"/reports/defects/?site={w.site.pk}&building=Nowhere"))[1] == []


@pytest.mark.parametrize("view", ["customer", "internal"])
def test_customer_view_keeps_priority_severity_and_contract(client, view):
    w = Defects()
    w.login(client)
    url = f"/reports/defects/?site={w.site.pk}&view={view}"
    keep = ["Priority", "Severity", "Contract"]
    head, rows = page_rows(client.get(url))
    xhead, xrows = xlsx_rows(client.get(url + "&export=xlsx"))
    for header in (head, xhead):
        assert all(k in header for k in keep)
    internal_only = {"Material required", "Labour required", "Plant required"}
    assert (internal_only <= set(head)) == (view == "internal") and (internal_only <= set(xhead)) == (view == "internal")
    for header, body in ((head, rows), (xhead, xrows)):
        contracts = {r[header.index("Contract")] for r in body}
        assert contracts == {"Alpha contract", "Bravo contract"}
        d1 = next(r for r in body if r[header.index("Description")] == "D1 alpha fire b1")
        assert (d1[header.index("Priority")], d1[header.index("Severity")], d1[header.index("Contract")]) == (
            "1", w.d1.severity.name, "Alpha contract")


def test_export_follows_the_filters_through_the_view(client):
    w = Defects()
    w.login(client)
    base = f"/reports/defects/?site={w.site.pk}"
    unfiltered = xlsx_rows(client.get(base + "&export=xlsx"))
    assert len(unfiltered[1]) == 4
    cases = {
        f"contract={w.a.pk}": {"D1 alpha fire b1", "D3 alpha cctv b1"},
        f"contract={w.b.pk}": {"D2 bravo cctv b2", "D4 bravo fire b2"},
        f"group={w.fire.pk}": {"D1 alpha fire b1", "D4 bravo fire b2"},
        f"group={w.cctv.pk}": {"D2 bravo cctv b2", "D3 alpha cctv b1"},
        "building=B1": {"D1 alpha fire b1", "D3 alpha cctv b1"},
        "building=B2": {"D2 bravo cctv b2", "D4 bravo fire b2"},
        "priority=1": {"D1 alpha fire b1"},
        "priority=2": {"D1 alpha fire b1", "D3 alpha cctv b1", "D4 bravo fire b2"},
        "priority=3": {"D1 alpha fire b1", "D2 bravo cctv b2", "D3 alpha cctv b1", "D4 bravo fire b2"},
    }
    combined = f"contract={w.a.pk}&group={w.fire.pk}&building=B1&priority=1"
    cases[combined] = {"D1 alpha fire b1"}
    for query, expected in cases.items():
        head, rows = page_rows(client.get(f"{base}&{query}"))
        xhead, xrows = xlsx_rows(client.get(f"{base}&{query}&export=xlsx"))
        assert descriptions(rows, head) == expected, query
        assert xhead == head and xrows == rows, query  # the export carries the page's rows, same order, same text
        if len(expected) < 4:
            assert xrows != unfiltered[1], query
    # the one that filters nothing away (priority 3 covers every open defect) equals the unfiltered export
    assert xlsx_rows(client.get(f"{base}&priority=3&export=xlsx"))[1] == unfiltered[1]


# -- 4. GST per contract --------------------------------------------------------------------------------------------
def test_gst_comes_from_the_rounds_own_contract():
    w = World()
    rid_a, _ = w.service_round(w.a)  # three Fire assets at 100.00, GST exclusive
    rid_b, _ = w.service_round(w.b)  # three Fire assets at 200.00, GST inclusive
    ta, tb = billing_api.round_totals(rid_a), billing_api.round_totals(rid_b)
    assert (ta["gst_setting"], ta["subtotal"], ta["gst"], ta["total"]) == ("exclusive", Decimal("300.00"), Decimal("30.00"), Decimal("330.00"))
    assert (tb["gst_setting"], tb["subtotal"], tb["gst"], tb["total"]) == ("inclusive", Decimal("600.00"), Decimal("54.55"), Decimal("600.00"))
    # the Billing Report's Totals section follows the round's contract too
    for rid, label, gst, total in ((rid_a, "GST (added)", "30.00", "330.00"), (rid_b, "GST (included)", "54.55", "600.00")):
        totals = next(s for s in data.billing(rid)["sections"] if s["heading"] == "Totals")
        assert [(r[0], cell_text(r[1])) for r in totals["rows"]][1:] == [(label, gst), ("Total", total)]
    # the other way round: swapping the settings swaps the totals, so the setting is read per round at the time
    Contract.objects.filter(pk=w.a.pk).update(gst_setting="inclusive")
    Contract.objects.filter(pk=w.b.pk).update(gst_setting="exclusive")
    ta, tb = billing_api.round_totals(rid_a), billing_api.round_totals(rid_b)
    assert (ta["gst"], ta["total"]) == (Decimal("27.27"), Decimal("300.00"))
    assert (tb["gst"], tb["total"]) == (Decimal("60.00"), Decimal("660.00"))


# -- 5. sheet template per contract ---------------------------------------------------------------------------------
def _headings(workbook_bytes):
    ws = next(s for s in load_workbook(io.BytesIO(workbook_bytes)).worksheets if s.title == "Fire")
    return [c.value for c in ws[1] if c.value], [c.value for c in ws[2] if c.value]


def test_the_sheet_template_comes_from_the_rounds_own_contract():
    w = World()
    first = rounds_api.default_template(w.a.pk)
    second = rounds_api.default_template(w.b.pk)
    assert first != second
    # B's active template: the Result column is called "Outcome of service" and comes last
    template = SheetTemplate.objects.get(pk=second)
    result = TemplateField.objects.get(template=template, key="result")
    result.label, result.order = "Outcome of service", 999
    result.save()
    rid_a = rounds_api.plan_round(w.site.pk, w.a.pk, "T-A", ["6M"], START, END)
    rid_b = rounds_api.plan_round(w.site.pk, w.b.pk, "T-B", ["12M"], START, END)
    (cid_a,) = rounds_api.allocate(rid_a, [{"technicians": ["T1"], "by": "all"}])
    (cid_b,) = rounds_api.allocate(rid_b, [{"technicians": ["T1"], "by": "all"}])
    keys_a, labels_a = _headings(rounds_api.generate(cid_a))
    keys_b, labels_b = _headings(rounds_api.generate(cid_b))
    assert "Outcome of service *" in labels_b and "Outcome of service *" not in labels_a
    assert "Result *" in labels_a and "Result *" not in labels_b
    assert keys_a.index("result") < keys_a.index("tech_notes") and keys_b.index("result") > keys_b.index("tech_notes")
    assert keys_b[-1] == "result" and keys_a != keys_b
    # and the meta of each workbook names its own template, not the other's
    assert SheetTemplate.objects.get(pk=first).contract_id == w.a.pk and SheetTemplate.objects.get(pk=second).contract_id == w.b.pk


# -- 6. Round.__str__ -----------------------------------------------------------------------------------------------
def test_round_str_carries_the_contract_number_or_the_contract_id():
    w = World(rules=False)
    rnd = Round.objects.get(pk=rounds_api.plan_round(w.site.pk, w.b.pk, "2027 H1", ["6M"], START, END))
    assert str(rnd) == f"{w.site.code} N-B 2027 H1"
    Contract.objects.filter(pk=w.b.pk).update(number="")
    rnd = Round.objects.get(pk=rnd.pk)
    assert str(rnd) == f"{w.site.code} {w.b.pk} 2027 H1"
