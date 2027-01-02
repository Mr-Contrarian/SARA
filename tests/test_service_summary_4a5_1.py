"""Stage 4a5-1 test round: service counts take the round's numbers, count a result under each of its work orders,
and the service summary report totals each site on its own."""
from datetime import date

import pytest

from sara.core.models import Asset, Frequency, Round, Site
from sara.modules.reports import data
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import ResultWorkOrder, RoundResult
from sara.modules.work_order_rules import api as rules_api

from .test_reports import approved, w  # noqa: F401 - fixtures

pytestmark = pytest.mark.django_db
KEYS = ("serviced", "passed", "failed", "not_tested")


def test_counts_and_report_list_the_rounds_edited_number_not_the_rules(w):  # noqa: F811
    rule_numbers = {r["id"]: r["client_wo"]
                    for r in rules_api.list_rules(Round.objects.get(pk=w.round_id).contract_id)}
    own = rules_api.round_numbers(w.round_id)
    rules_api.set_round_numbers(w.round_id, {rid: {"client_wo": f"GRID-{rid}"} for rid in own})  # before approval
    approved(w, 3)
    used = {x.rule_id for x in ResultWorkOrder.objects.filter(result__round_id=w.round_id)}
    assert used and all(rule_numbers[rid] != f"GRID-{rid}" for rid in used)
    expect = {f"GRID-{rid}" for rid in used}
    assert {c["client_wo"] for c in returns_api.service_counts(w.site.client_id)} == expect
    report = data.service_summary(w.site.client_id)["sections"][0]["rows"]
    assert {row[1] for row in report if row[1]} == expect


def test_one_result_with_two_work_order_links_counts_under_both(w):  # noqa: F811
    approved(w, 1)
    (result,) = RoundResult.objects.filter(round_id=w.round_id)
    ResultWorkOrder.objects.filter(result=result).delete()
    rule_of = {}
    for row in rules_api.round_number_rows(w.round_id):
        rule_of.setdefault(row["frequency"], row["rule_id"])
    assert {"6M", "12M"} <= set(rule_of)
    for code in ("6M", "12M"):
        ResultWorkOrder.objects.create(result=result, frequency=Frequency.objects.get(code=code), rule_id=rule_of[code])
    counts = returns_api.service_counts(w.site.client_id)
    assert sorted((c["frequency_code"], c["serviced"]) for c in counts) == [("12M", 1), ("6M", 1)]


def test_each_site_total_row_is_that_sites_own_and_the_grand_total_is_their_sum(w):  # noqa: F811
    approved(w, 3)
    first = Site.objects.get(code="DEMO-S1")
    second = Site.objects.get(code="DEMO-S2")
    assert second.client_id == first.client_id
    rnd = Round.objects.create(site=second, contract=Round.objects.get(pk=w.round_id).contract, period_label="S2 R1")
    for asset, result in zip(Asset.objects.filter(site=second).order_by("pk")[:2],
                             (RoundResult.Result.PASS, RoundResult.Result.FAIL)):
        RoundResult.objects.create(round=rnd, asset=asset, source_return_id=w.ret, result=result,
                                   date_serviced=date.today())
    section = data.service_summary(first.client_id)["sections"][0]
    rows = section["rows"]
    # Grouped by site (4a8): each site's heading row carries its row count and the sum of its counts.
    totals = {r[0].split(" (")[0] + " total": r[5:] for i, r in enumerate(rows) if i in section["bold"] and "(" in str(r[0])}
    s1 = [sum(c[k] for c in returns_api.service_counts(first.client_id, site_ids=[first.pk])) for k in KEYS]
    assert s1[0] > 3 and totals == {"DEMO-S1 total": s1, "DEMO-S2 total": [2, 1, 1, 0]}  # S1: 3 results, 2 frequencies each
    assert rows[-1][0] == "Total" and rows[-1][5:] == [a + b for a, b in zip(s1, [2, 1, 1, 0])]
    for label, tot in totals.items():  # each total is the sum of that site's own lines
        lines = [r for r in rows if r[0] == label.split()[0]]
        assert lines and [sum(r[i] for r in lines) for i in range(5, 9)] == tot
