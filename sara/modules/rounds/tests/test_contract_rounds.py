"""Stage 4a2: a round belongs to one contract; one site serves every contract of its client."""
from datetime import date

import pytest
from django.core.exceptions import ValidationError

from sara.core.models import AssetClass, ClassGroup, Contract, Round, Technician
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.rounds import api as rounds_api
from sara.modules.work_order_rules import api as rules_api
from sara.modules.work_order_rules.api import upsert_rule

pytestmark = pytest.mark.django_db


def _world():
    """One client, one site, two contracts: A has a CCTV rule, B an Access Control rule; two assets of each."""
    a = make_contract()
    b = Contract.objects.create(client=a.client, name="Other contract", number="N-B", start_date=date(2026, 1, 1))
    site = make_site(a)
    Technician.objects.get_or_create(initials="T1", defaults={"name": "Tee"})
    f6 = rounds_api.Frequency.objects.get(code="6M")
    groups = {n: ClassGroup.objects.get(name=n) for n in ("CCTV", "Access Control")}
    classes = {n: AssetClass.objects.get_or_create(group=g, name=f"4a2 {n}")[0] for n, g in groups.items()}
    assets = {n: [make_asset(site, asset_class=c) for _ in range(2)] for n, c in classes.items()}
    for contract, name in ((a, "CCTV"), (b, "Access Control")):
        upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=groups[name].pk, frequency_id=f6.pk,
                    valid_from=date(2026, 1, 1))
    return a, b, site, assets


def test_allocate_leaves_another_contracts_assets_out():
    a, b, site, assets = _world()
    rid = rounds_api.plan_round(site.pk, a.pk, "2027-H1", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    (cid,) = rounds_api.allocate(rid, [{"technicians": ["T1"], "by": "all"}])
    assert set(rounds_api.copy_asset_ids(cid)) == {x.pk for x in assets["CCTV"]}
    rid_b = rounds_api.plan_round(site.pk, b.pk, "2027-H1", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    (cid_b,) = rounds_api.allocate(rid_b, [{"technicians": ["T1"], "by": "all"}])
    assert set(rounds_api.copy_asset_ids(cid_b)) == {x.pk for x in assets["Access Control"]}
    with pytest.raises(ValidationError, match="unknown subsystem: Access Control"):
        rounds_api.allocate(rid, [{"technicians": ["T1"], "by": "subsystem", "values": ["Access Control"]}])


def test_file_name_carries_the_contract_number_or_id():
    a, b, site, _ = _world()
    rid = rounds_api.plan_round(site.pk, a.pk, "2027 H1/x", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    (cid,) = rounds_api.allocate(rid, [{"technicians": ["T1"], "by": "all"}])
    copy = rounds_api.WorkbookCopy.objects.get(pk=cid)
    assert rounds_api.file_name(copy) == f"{site.code}_N-{a.client.code}_2027-H1-x_copy1_v1.xlsx"
    Contract.objects.filter(pk=a.pk).update(number="")
    copy = rounds_api.WorkbookCopy.objects.get(pk=cid)
    assert rounds_api.file_name(copy) == f"{site.code}_{a.pk}_2027-H1-x_copy1_v1.xlsx"


def test_plan_round_refuses_a_contract_of_another_client():
    a, _, site, _ = _world()
    foreign = make_contract()
    with pytest.raises(ValidationError, match="The contract belongs to a different client than the site."):
        rounds_api.plan_round(site.pk, foreign.pk, "2027-H1", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
    assert not Round.objects.filter(site=site).exists()
    rnd = Round(site=site, contract=foreign, period_label="x")
    with pytest.raises(ValidationError) as exc:
        rnd.clean()
    assert exc.value.message_dict == {"contract": ["The contract belongs to a different client than the site."]}


def test_sites_for_contract_lists_the_sites_its_rules_name():
    a, b, site, _ = _world()
    second = make_site(client=a.client, code="ZZ")
    group = ClassGroup.objects.get(name="CCTV")
    upsert_rule(contract_id=a.pk, site_id=second.pk, class_group_id=group.pk,
                frequency_id=rounds_api.Frequency.objects.get(code="12M").pk, valid_from=date(2026, 1, 1))
    assert rules_api.sites_for_contract(a.pk) == sorted([site.pk, second.pk], key=lambda pk: {site.pk: site.code, second.pk: "ZZ"}[pk])
    assert rules_api.sites_for_contract(b.pk) == [site.pk]


def test_rule_overlap_across_contracts_names_the_other_contract():
    a, b, site, _ = _world()
    with pytest.raises(ValidationError, match="Other contract"):
        upsert_rule(contract_id=a.pk, site_id=site.pk, class_group_id=ClassGroup.objects.get(name="Access Control").pk,
                    frequency_id=rounds_api.Frequency.objects.get(code="6M").pk, valid_from=date(2026, 6, 1))
