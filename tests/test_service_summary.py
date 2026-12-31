"""Stage 4a5-1 brief 4: the Service summary report, its counts and its customer template kind."""
from datetime import date, timedelta

import pytest

from sara.modules.customer_reports import rows as cr_rows
from sara.modules.customer_reports import sources
from sara.modules.reports import data
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import RoundResult

from .test_reports import approved, user_in, w  # noqa: F401 - fixtures

pytestmark = pytest.mark.django_db


def test_counts_serviced_passed_and_totals(w):  # noqa: F811
    approved(w, 3)
    cid = w.site.client_id
    counts = returns_api.service_counts(cid)
    assert counts and all(c["site_id"] == w.site.pk for c in counts)
    assert all(c["serviced"] == c["passed"] + c["failed"] for c in counts)
    rep = data.service_summary(cid)
    rows = rep["sections"][0]["rows"]
    assert rows[-1][0] == "Total" and rows[-2][0].endswith("total")
    assert rows[-1][5] == sum(c["serviced"] for c in counts)


def test_date_filter_and_round_filter(w):  # noqa: F811
    approved(w, 2)
    cid = w.site.client_id
    assert returns_api.service_counts(cid, round_id=w.round_id)
    tomorrow = date.today() + timedelta(days=1)
    assert returns_api.service_counts(cid, date_from=tomorrow) == []
    assert returns_api.service_counts(cid, date_to=date.today())
    assert returns_api.service_counts(cid, site_ids=[w.site.pk + 999]) == []


def test_not_tested_and_removed(w):  # noqa: F811
    approved(w, 2)
    RoundResult.objects.filter(round_id=w.round_id).update(result=RoundResult.Result.NOT_TESTED_ACCESS)
    counts = returns_api.service_counts(w.site.client_id)
    assert sum(c["serviced"] for c in counts) == 0 and sum(c["not_tested"] for c in counts) > 0
    RoundResult.objects.filter(round_id=w.round_id).update(result=RoundResult.Result.REMOVED)
    assert returns_api.service_counts(w.site.client_id) == []


def test_page_export_and_template_kind(w, client):  # noqa: F811
    approved(w, 2)
    client.force_login(user_in("Viewer"))
    url = f"/reports/service-summary/?client={w.site.client_id}"
    assert client.get(url).status_code == 200
    assert client.get(url + "&export=xlsx").content[:2] == b"PK"
    assert client.get("/reports/service-summary/").status_code == 200  # no client: nothing shown
    keys = [k for k, _, _ in sources.sources_for("service_summary")]
    assert {"client_wo", "serviced", "not_tested"} <= set(keys)
    assert not sources.asset_kind("service_summary")
    d = cr_rows.build("service_summary", {"round_id": w.round_id})
    assert d.rows and d.rows[0]["serviced"] >= 0


def test_template_site_scope_matches_report_and_counts_are_numbers(w):  # noqa: F811
    """Brief 7.14: a site scope reads all results of the site's rounds, with the report's counts, as numbers."""
    approved(w, 3)
    cid = w.site.client_id
    d = cr_rows.build("service_summary", {"site_id": w.site.pk, "contract_id": None})
    counts = returns_api.service_counts(cid, None, [w.site.pk])
    assert len(d.rows) == len(counts) > 0
    for key in ("serviced", "passed", "failed", "not_tested"):
        assert all(type(r[key]) is int for r in d.rows)
        assert sum(r[key] for r in d.rows) == sum(c[key] for c in counts)
    rep_rows = data.service_summary(cid, site_ids=[w.site.pk])["sections"][0]["rows"]
    assert rep_rows[-1][5] == sum(r["serviced"] for r in d.rows)
    by_round = cr_rows.build("service_summary", {"round_id": w.round_id})
    assert sum(r["serviced"] for r in by_round.rows) == sum(r["serviced"] for r in d.rows)  # one approved round
    assert d.client_id == cid
    with pytest.raises(cr_rows.ScopeError):
        cr_rows.build("service_summary", {"site_id": 0})


def test_template_site_scope_from_request_and_screen(w, client):  # noqa: F811
    from sara.modules.customer_reports.views import scope_from

    assert scope_from("service_summary", {"site": str(w.site.pk)}) == {"site_id": w.site.pk, "contract_id": None}
    assert scope_from("service_summary", {"round": "5", "site": "9"}) == {"round_id": 5}
    assert scope_from("billing", {"site": "9"}) == {}


def test_result_without_work_order_counts_under_no_work_order(w):  # noqa: F811
    from sara.modules.returns.models import ResultWorkOrder

    approved(w, 2)
    ResultWorkOrder.objects.filter(result__round_id=w.round_id).delete()
    counts = returns_api.service_counts(w.site.client_id)
    assert {(c["client_wo"], c["frequency_code"]) for c in counts} == {("(no work order)", "-")}
    rows = data.service_summary(w.site.client_id)["sections"][0]["rows"]
    assert any(r[1] == "(no work order)" or "(no work order)" in map(str, r) for r in rows)
