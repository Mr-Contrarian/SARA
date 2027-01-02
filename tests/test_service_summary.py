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
    bold = rep["sections"][0]["bold"]
    assert rows[-1][0] == "Total" and rows[-2][0] == "DEMO-S1"  # grouped by site: a heading row per site (4a8)
    assert rows[-1][5] == sum(c["serviced"] for c in counts)
    heading = next(r for i, r in enumerate(rows) if i in bold and r[0].startswith("DEMO-S1 ("))
    assert heading[5] == rows[-1][5]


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


@pytest.mark.parametrize("scope_of", [lambda w: {"round_id": w.round_id},
                                      lambda w: {"site_id": w.site.pk, "contract_id": None}])
def test_template_writes_counts_as_numeric_cells(w, scope_of):  # noqa: F811
    """Brief 7.14: serviced, passed, failed and not tested are numeric cells (round and site scope)."""
    import io

    from openpyxl import load_workbook

    from sara.modules.customer_reports import api as cr_api
    from sara.modules.customer_reports.models import TemplateColumn
    from sara.modules.customer_reports.tests.helpers import make_template, tiny_workbook

    approved(w, 3)
    tpl = make_template(client=w.site.client, kind="service_summary",
                        data=tiny_workbook(headings=("Class", "Serviced", "Passed", "Failed", "Not tested")))
    for letter, key in zip("ABCDE", ("class", "serviced", "passed", "failed", "not_tested")):
        TemplateColumn.objects.create(template=tpl, letter=letter, source_key=key)  # type left at the default, text
    blob, report = cr_api.fill(tpl.pk, scope_of(w))
    ws = load_workbook(io.BytesIO(blob))["Data"]
    cells = [[c for c in row] for row in ws.iter_rows(min_row=tpl.first_data_row, max_col=5) if row[0].value]
    assert cells and not report["issues"]
    for row in cells:
        for cell in row[1:]:
            assert cell.data_type == "n" and type(cell.value) in (int, float), cell.value
    total = sum(c["serviced"] for c in returns_api.service_counts(w.site.client_id))
    assert sum(row[1].value for row in cells) == total
