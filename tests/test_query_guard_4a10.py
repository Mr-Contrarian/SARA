"""Stage 4a10 item 3: no list screen or report runs more queries when it shows three times the rows.

Each screen is rendered with N and then 3N assets (each with a defect, a result in the test round and a billing
line), spread over several classes and rooms, and the query count must not grow (tests/query_guard.py).
"""
from datetime import date

import pytest
from django.contrib.auth import get_user_model

from sara.core.models import Asset, AssetClass, ClassGroup, ClientClassCode, Defect, Location, SeverityLevel, SeverityScale
from sara.modules.billing.models import BillingLine
from sara.modules.returns.models import ResultWorkOrder, RoundResult
from sara.modules.rounds.models import CopyAsset
from sara.modules.work_order_rules.models import WorkOrderRule
from tests.query_guard import assert_flat
from tests.test_reports import approved, w  # noqa: F401 - fixtures

pytestmark = pytest.mark.django_db

PER = 2  # assets per class and room


class World:
    """The demo round with one approved result, and a `grow(n)` that adds n more assets with everything on them."""

    def __init__(self, w):
        self.w = w
        approved(w, 1)
        self.site = w.site
        self.rnd_id = w.round_id
        self.template = BillingLine.objects.filter(round_id=w.round_id).first()
        self.rule = WorkOrderRule.objects.get(pk=self.template.work_order_rule_id)
        self.freq = self.template.frequency
        self.groups = list(ClassGroup.objects.filter(parent__isnull=True).order_by("pk"))
        self.level = SeverityLevel.objects.create(scale=SeverityScale.objects.create(name="Guard scale"), rank=1,
                                                  name="Major")
        self.made = 0

    def grow(self, n):
        for _ in range(n):
            i = self.made
            self.made += 1
            # a new class and a new room for every PER assets, so class and room counts grow with the rows too
            cls, _ = AssetClass.objects.get_or_create(group=self.groups[(i // PER) % len(self.groups)],
                                                      name=f"Guard class {i // PER}")
            # the barcode is required and the new assets have none: Capture next visit lists them
            ClientClassCode.objects.get_or_create(client=self.site.client, asset_class=cls, defaults={
                "code": f"G{cls.pk}", "barcode_required": True})
            room, _ = Location.objects.get_or_create(site=self.site, level1="Guard block", level2=f"Room {i // PER}")
            asset = Asset.objects.create(site=self.site, location=room, asset_class=cls,
                                         values={"description": f"Guard {i}"})
            Defect.objects.create(asset=asset, location=asset.location, round_id=self.rnd_id, severity=self.level,
                                  description=f"Defect {i}")
            CopyAsset.objects.create(copy_id=self.w.copy_id, asset=asset)
            result = RoundResult.objects.create(
                round_id=self.rnd_id, asset=asset, source_return_id=self.w.ret, result=RoundResult.Result.PASS,
                tech_initials="DT1", date_serviced=date.today())
            result.frequencies.add(self.freq)
            ResultWorkOrder.objects.create(result=result, frequency=self.freq, rule=self.rule)
            line = self.template
            BillingLine.objects.create(
                kind=line.kind, round_id=self.rnd_id, result=result, frequency=self.freq, work_order_rule=self.rule,
                contract_number=line.contract_number, client_wo=line.client_wo, contractor_wo=line.contractor_wo,
                asset_ref=asset.asset_ref, class_name=asset.asset_class.name, subsystem_name=line.subsystem_name,
                frequency_code=line.frequency_code, unit_price=line.unit_price, total=line.total, qty=line.qty)


@pytest.fixture
def world(w, client):  # noqa: F811
    client.force_login(get_user_model().objects.create_superuser("guard-admin", password="x"))
    return World(w)


SCREENS = {
    "capture": lambda x: f"/contracts/capture-next-visit/?site={x.site.pk}",
    "asset_register": lambda x: f"/reports/asset-register/?site={x.site.pk}",
    "defect_report": lambda x: f"/reports/defects/?site={x.site.pk}",
    "service_summary": lambda x: f"/reports/service-summary/?client={x.site.client_id}",
    "assurance": lambda x: f"/reports/assurance/?round={x.rnd_id}",
    "billing": lambda x: f"/reports/billing/?round={x.rnd_id}",
    "lookup_filter_list": lambda x: f"/reports/lookup/?site={x.site.pk}&level1=Guard+block",
    "assets": lambda x: "/contracts/assets/",
    "home": lambda x: "/",
}


@pytest.mark.parametrize("screen", sorted(SCREENS))
def test_query_count_does_not_grow_with_rows(client, world, screen):
    assert_flat(client, SCREENS[screen](world), world.grow, small=20)


def test_asset_lookup_card_does_not_grow_with_the_assets_around_it(client, world):
    world.grow(1)
    card = Asset.objects.get(values__description="Guard 0")
    assert_flat(client, f"/reports/lookup/?asset={card.pk}", world.grow, small=20)


class PlainWorld:
    """A site with the default client layouts (which carry the work order columns) and no rounds."""

    def __init__(self):
        from sara.core.tests.helpers import make_contract, make_site

        self.site = make_site(make_contract())
        self.groups = list(ClassGroup.objects.filter(parent__isnull=True).order_by("pk"))
        self.level = SeverityLevel.objects.create(scale=SeverityScale.objects.create(name="Plain scale"), rank=1,
                                                  name="Major")
        self.made = 0

    def grow(self, n):
        for _ in range(n):
            i = self.made
            self.made += 1
            cls, _ = AssetClass.objects.get_or_create(group=self.groups[(i // PER) % len(self.groups)],
                                                      name=f"Plain class {i // PER}")
            room, _ = Location.objects.get_or_create(site=self.site, level1="Plain block", level2=f"Room {i // PER}")
            asset = Asset.objects.create(site=self.site, location=room, asset_class=cls,
                                         values={"description": f"Plain {i}"})
            Defect.objects.create(asset=asset, severity=self.level, description=f"Plain defect {i}")


@pytest.mark.parametrize("path", ["asset-register", "defects"])
def test_register_and_defect_report_class_lookups_do_not_grow_with_the_classes(client, path):
    """4a10 fix 2: these two walked the class tree once per distinct class (the demo client's layout hides it)."""
    client.force_login(get_user_model().objects.create_superuser("plain-admin", password="x"))
    world = PlainWorld()
    assert_flat(client, f"/reports/{path}/?site={world.site.pk}", world.grow, small=20)


BUDGETS = {"capture": 30}  # measured 27  # measured count plus a small margin (4a11 D2)


def test_capture_next_visit_stays_within_its_query_budget(client, world):
    from tests.query_guard import count_queries
    world.grow(20)
    url = SCREENS["capture"](world)
    count_queries(client, url)  # warm-up
    used = count_queries(client, url)
    assert used <= BUDGETS["capture"], used
