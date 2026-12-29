from sara.core.tests.helpers import contract_for  # noqa: E402
"""Brief 10.1 to 10.3, 10.6, 10.8: frequencies, variants, lump sums on DEMO-S2, frozen copies, unpriced scope."""
import io
from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings
from openpyxl import load_workbook

from sara.core.models import Asset, AssetClass, Site
from sara.modules.billing import api as billing_api
from sara.modules.billing.models import BillingLine
from sara.modules.pricing import api as pricing_api
from sara.modules.returns import api as returns_api
from sara.modules.rounds import api as rounds_api
from sara.modules.work_order_rules import api as rules_api

from .helpers import GOOD, W
from .test_lines import approve, set_rules

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def codes(lines):
    return sorted(x.frequency_code for x in lines)


# -- 10.1 -------------------------------------------------------------------------------------------
def test_bill_each_bills_every_frequency_and_supersede_only_the_higher(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    assert codes(BillingLine.objects.all()) == ["12M", "6M"]
    BillingLine.objects.all().delete()
    contract = contract_for(w.site)
    contract.multi_frequency_rule = contract.MultiFrequencyRule.SUPERSEDE
    contract.save()
    w2 = W()
    approve(w2, [(w2.refs[0], dict(GOOD))])
    assert codes(BillingLine.objects.filter(round_id=w2.round_id)) == ["12M"]


# -- 10.2 -------------------------------------------------------------------------------------------
def test_variant_class_prices_from_the_variants_rate_line(w):
    actions, seen = [], {}
    for ref in w.refs:
        asset = Asset.objects.get(asset_ref=ref)
        if asset.asset_class.rate_variant_required and asset.rate_variant not in seen:
            seen[asset.rate_variant] = ref
            actions.append((ref, dict(GOOD)))
    assert len(seen) == 2, seen
    approve(w, actions)
    price = {}
    for variant, ref in seen.items():
        line = BillingLine.objects.get(round_id=w.round_id, asset_ref=ref, frequency_code="12M")
        assert line.rate_variant == variant
        rate = [r for r in pricing_api.list_rate_lines(contract_for(w.site).pk)
                if r["kind"] == "service" and r["variant"] == variant
                and r["asset_class_id"] == Asset.objects.get(asset_ref=ref).asset_class_id
                and r["frequency_id"] == line.frequency_id]
        assert line.unit_price == rate[0]["unit_price"]
        price[variant] = line.unit_price
    assert len(set(price.values())) == 2 and abs(price["Large"] - [v for k, v in price.items() if k != "Large"][0]) == Decimal("12.00")


# -- 10.3: DEMO-S2 lump sum -------------------------------------------------------------------------
class S2(W):
    """A DEMO-S2 round with two copies; the CCTV copy holds the assets of the fixed 12M rule."""

    def __init__(self):
        self.site = Site.objects.get(code="DEMO-S2")
        self.round_id = rounds_api.plan_round(self.site.pk, contract_for(self.site).pk, "S2 1", ["6M", "12M"], date(2027, 3, 1), date(2027, 3, 31))
        self.user = get_user_model().objects.create_user("coord2")
        self.copy_ids = rounds_api.allocate(self.round_id, [
            {"technicians": ["DT1"], "by": "subsystem", "values": ["CCTV"]},
            {"technicians": ["DT1"], "by": "subsystem", "values": ["Intruder Detection", "Access Control", "Fire", "Intercom"]}])
        self.copy_id = self.copy_ids[0]
        self.sheets = {}
        for cid in self.copy_ids:
            data = rounds_api.generate(cid)
            self.sheets[cid] = data
        self.data = self.sheets[self.copy_ids[0]]
        wb = load_workbook(io.BytesIO(self.data))
        ws = wb["CCTV"]
        self.refs = [ws.cell(row=r, column=1).value for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value]

    def stage_copy(self, copy_id, sheet, actions):
        wb = load_workbook(io.BytesIO(self.sheets[copy_id]))
        ws = wb[sheet]
        cols = {c.value: c.column for c in ws[1] if c.value}
        for ref, values in actions:
            row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value == ref)
            for key, value in values.items():
                ws.cell(row=row, column=cols[key]).value = value
        out = io.BytesIO()
        wb.save(out)
        ret = returns_api.stage_return(copy_id, out.getvalue(), self.user)
        for e in returns_api.review(ret)["exceptions"]:
            if not e["resolution"]:
                returns_api.resolve(e["id"], "accept", self.user)
        return ret


def test_lump_sum_written_once_at_the_last_copy_with_results_at_zero(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        s2 = S2()
        first = s2.stage_copy(s2.copy_ids[0], "CCTV", [(s2.refs[0], dict(GOOD))])
        returns_api.approve(first, s2.user)
        assert not BillingLine.objects.filter(round_id=s2.round_id, kind="lump_sum").exists()
        assert BillingLine.objects.filter(round_id=s2.round_id, kind="asset").exists()
        wb = load_workbook(io.BytesIO(s2.sheets[s2.copy_ids[1]]))
        sheet = next(n for n in wb.sheetnames if n != "CCTV" and wb[n].max_row >= 3)
        ref2 = wb[sheet].cell(row=3, column=1).value
        second = s2.stage_copy(s2.copy_ids[1], sheet, [(ref2, dict(GOOD))])
        returns_api.approve(second, s2.user)
        (lump,) = BillingLine.objects.filter(round_id=s2.round_id, kind="lump_sum")
        assert lump.total == lump.unit_price == Decimal("950.00") and lump.frequency_code == "12M"
        assert lump.client_wo == "C-DEMO-S2-CCT-12M"
        # the CCTV result sits under the lump sum at 0.00 with no asset line for the fixed rule
        assert not BillingLine.objects.filter(kind="asset", work_order_rule=lump.work_order_rule).exists()
        page = billing_page(s2.round_id)
        assert s2.refs[0] in page and "lump sum" in page.lower() and "950.00" in page


def test_fixed_rule_with_no_linked_result_writes_nothing_and_is_listed(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        s2 = S2()
        # service only the non-CCTV copy; the CCTV copy is returned with no serviced row
        wb = load_workbook(io.BytesIO(s2.sheets[s2.copy_ids[1]]))
        sheet = next(n for n in wb.sheetnames if wb[n].max_row >= 3)
        ref2 = wb[sheet].cell(row=3, column=1).value
        returns_api.approve(s2.stage_copy(s2.copy_ids[1], sheet, [(ref2, dict(GOOD))]), s2.user)
        returns_api.approve(s2.stage_copy(s2.copy_ids[0], "CCTV", []), s2.user)
        assert not BillingLine.objects.filter(round_id=s2.round_id, kind="lump_sum").exists()
        page = billing_page(s2.round_id)
        assert "lump sum not billed: no results" in page.lower()


# -- 10.6 -------------------------------------------------------------------------------------------
def test_lines_are_frozen_copies(w):
    approve(w, [(w.refs[0], dict(GOOD))])
    before = [(x.pk, x.class_name, x.client_wo, x.unit_price, x.total) for x in BillingLine.objects.order_by("pk")]
    asset = Asset.objects.get(asset_ref=w.refs[0])
    AssetClass.objects.filter(pk=asset.asset_class_id).update(name="Renamed class")
    for r in rules_api.list_rules(contract_for(w.site).pk):
        rules_api.upsert_rule(
            contract_id=contract_for(w.site).pk, site_id=r["site_id"], class_group_id=r["class_group_id"],
            frequency_id=r["frequency_id"], valid_from=r["valid_from"], scope_location_ids=r["scope_location_ids"],
            client_wo="CHANGED-" + r["client_wo"], contractor_wo=r["contractor_wo"], valid_to=r["valid_to"],
            billable=r["billable"], billing_mode=r["billing_mode"], fixed_amount=r["fixed_amount"])
    for r in pricing_api.list_rate_lines(contract_for(w.site).pk):
        if r["kind"] == "service":
            pricing_api.set_rate_line(
                contract_id=contract_for(w.site).pk, kind="service", asset_class_id=r["asset_class_id"],
                frequency_id=r["frequency_id"], variant=r["variant"], unit_price=r["unit_price"] + 1)
    after = [(x.pk, x.class_name, x.client_wo, x.unit_price, x.total) for x in BillingLine.objects.order_by("pk")]
    assert after == before


def test_half_cent_gst_rounds_up(w):
    assert billing_api.gst_for(Decimal("10.05"), "exclusive") == Decimal("1.01")
    assert billing_api.gst_for(Decimal("0.05"), "exclusive") == Decimal("0.01")
    assert billing_api.gst_for(Decimal("110.00"), "inclusive") == Decimal("10.00")
    assert billing_api.gst_for(Decimal("10.05"), "none") == Decimal("0.00")


# -- 10.8 -------------------------------------------------------------------------------------------
def _drop_rates(w):
    asset = Asset.objects.get(asset_ref=w.refs[0])
    for r in pricing_api.list_rate_lines(contract_for(w.site).pk):
        if r["kind"] == "service" and r["asset_class_id"] == asset.asset_class_id and r["variant"] == asset.rate_variant:
            pricing_api.delete_rate_line(contract_for(w.site).pk, "service", r["asset_class_id"], r["frequency_id"], r["variant"])


@pytest.mark.parametrize("changes", [{"billable": False},
                                     {"billing_mode": "fixed_per_round", "fixed_amount": Decimal("250.00")}])
def test_unpriced_never_raised_for_non_billable_or_fixed_rules(w, changes):
    set_rules(w, **changes)
    _drop_rates(w)
    w.stage([(w.refs[0], dict(GOOD))])
    assert [e for e in w.exceptions() if e["kind"] == "unpriced"] == []


def test_accepted_unpriced_writes_no_line_and_the_report_lists_it(w):
    _drop_rates(w)
    w.stage([(w.refs[0], dict(GOOD))])
    assert any(e["kind"] == "unpriced" for e in w.exceptions())
    returns_api.accept_routine(w.ret, w.user)
    assert any(e["kind"] == "unpriced" and not e["resolution"] for e in w.exceptions())
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert not BillingLine.objects.exists()
    page = billing_page(w.round_id)
    assert "Accepted without a rate" in page



def billing_page(round_id):
    """The Billing Report page as an admin sees it (billing tests may not import reports)."""
    from django.test import Client
    admin = get_user_model().objects.get_or_create(username="rep-admin", defaults={"is_superuser": True, "is_staff": True})[0]
    client = Client()
    client.force_login(admin)
    return client.get(f"/reports/billing/?round={round_id}").content.decode()
