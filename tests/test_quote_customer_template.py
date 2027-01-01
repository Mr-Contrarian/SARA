"""Stage 4c-2 section 1: hire lines, when-completed, and the quote kind of the customer defect template."""
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from sara.core import registry
from sara.modules.customer_reports import api as cr_api
from sara.modules.customer_reports import kinds, sources
from sara.modules.customer_reports.models import TemplateColumn, TemplateHeaderCell
from sara.modules.customer_reports.tests.helpers import make_template
from sara.modules.customer_reports.tests.pkg_helpers import build_package, read_parts
from sara.modules.quotes import builder
from sara.modules.quotes.models import QuoteLine

from .test_quote_builder import D, defect, rate, role, world, wt

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def test_hire_line_no_markup_by_default_and_markup_when_set():
    contract, site, level = world(markup="10")
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    ln = builder.add_line(q, "hire", defect_id=d.pk, description="Scissor lift", qty="2", cost="150.00")
    assert (ln.unit_price, ln.line_total) == (D("150.00"), D("300.00"))
    contract.markup_on_hire = True
    contract.save()
    builder.reprice(q)
    ln.refresh_from_db()
    assert (ln.unit_price, ln.line_total) == (D("165.00"), D("330.00"))


def test_bad_hire_lines_refused():
    from django.core.exceptions import ValidationError

    contract, site, level = world()
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    for kw in (dict(description="", qty="1", cost="1"), dict(description="x", qty="0", cost="1"),
               dict(description="x", qty="1", cost="-1")):
        with pytest.raises(ValidationError):
            builder.add_line(q, "hire", defect_id=d.pk, **kw)


def test_when_completed_saved_on_draft_only():
    contract, site, level = world()
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    builder.set_when_completed(q, d.pk, "  Within 2 weeks of approval  ")
    assert q.quote_defects.get().when_completed == "Within 2 weeks of approval"
    with pytest.raises(builder.QuoteError):
        builder.set_when_completed(q, d.pk + 999, "x")
    builder.add_line(q, "part", defect_id=d.pk, description="x", qty="1", cost="1")
    builder.issue(q)
    with pytest.raises(builder.QuoteError):
        builder.set_when_completed(q, d.pk, "later")


def _quote_with_lines():
    contract, site, level = world(markup="10")
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    builder.add_line(q, "remedial", defect_id=d.pk, qty="1", rate_line_id=rate(contract, "100.00").pk)
    builder.add_line(q, "labour", defect_id=d.pk, role_id=role("80", "1").pk, work_type_id=wt("Normal").pk, hours="2")
    builder.add_line(q, "part", defect_id=d.pk, description="Lens", qty="1", cost="10.00")
    builder.add_line(q, "part", defect_id=d.pk, description="Bracket", qty="1", cost="20.00")
    builder.add_line(q, "hire", defect_id=d.pk, description="Lift", qty="1", cost="50.00")
    builder.set_when_completed(q, d.pk, "Two weeks")
    return contract, site, d, q


def test_datasource_registered_and_values():
    contract, site, d, q = _quote_with_lines()
    src = registry.data_source(kinds.QUOTE)
    assert src and src["client"](q.pk) == contract.client_id
    found = src["build"](q.pk, True)
    row = found["defects"][0]
    assert row["defect_id"] == d.pk and row["quote_when"] == "Two weeks"
    assert row["quote_labour_hours"] == D("2.00") and row["quote_labour_rate"] == D("80.00")
    assert row["quote_sor_rate"] == D("100.00") and row["quote_hire"] == D("50.00")
    assert row["quote_material_total"] == D("33.00")  # 10.00 and 20.00 plus 10% markup
    assert any("several part lines" in n for n in row["_notes"])
    assert row["quote_defect_total"] == sum(ln.line_total for ln in q.lines.all())
    assert found["draft"] is True


def test_draft_needs_preview_and_cancelled_refused():
    _c, _s, _d, q = _quote_with_lines()
    src = registry.data_source(kinds.QUOTE)
    with pytest.raises(ValueError, match="Preview"):
        src["build"](q.pk, False)
    with pytest.raises(ValueError):
        src["build"](0, True)


def test_fill_quote_kind_through_api():
    contract, site, d, q = _quote_with_lines()
    tpl = make_template(client=site.client, kind="quote", data=build_package(), first_data_row=5)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="description")
    TemplateColumn.objects.create(template=tpl, letter="B", source_key="quote_defect_total", output_type="number")
    TemplateColumn.objects.create(template=tpl, letter="F", source_key="quote_when")
    TemplateHeaderCell.objects.create(template=tpl, cell="B2", source_key="quote_number")
    user = get_user_model().objects.create_user("qf", password="x")
    blob, report = cr_api.fill(tpl.pk, {"quote_id": q.pk, "preview": True}, user=user)
    sheet = read_parts(blob)["xl/worksheets/sheet2.xml"].decode()
    assert "Two weeks" in sheet and q.number in sheet
    assert report["rows_written"] == 1 and "DRAFT" in report["file_name"]
    assert any("several part lines" in n for n in report["notes"])
    with pytest.raises(cr_api.FillRefused):
        cr_api.fill(tpl.pk, {"quote_id": q.pk})  # a draft without Preview


def test_quote_sources_listed():
    assert sources.is_source(kinds.QUOTE, "quote_sor_rate")
    assert "quote_number" in sources.header_keys(kinds.QUOTE)
    assert not sources.is_source(kinds.DEFECTS, "quote_sor_rate")
    assert QuoteLine.Kind.HIRE == "hire"


def test_defect_report_default_includes_quoted_and_approved_and_shows_the_quote():
    from sara.core.models import Defect
    from sara.modules.reports import api as reports_api, data

    contract, site, level = world()
    d = defect(site, level)
    other = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    builder.add_line(q, "part", defect_id=d.pk, description="x", qty="1", cost="1")
    builder.issue(q)
    d.refresh_from_db()
    assert d.status == Defect.Status.QUOTED
    Defect.objects.filter(pk=other.pk).update(status=Defect.Status.CLOSED)
    sec = data.defects(site.pk)["sections"][0]
    assert len(sec["rows"]) == 1 and q.number in sec["rows"][0]
    assert reports_api.defect_ids(site.pk) == [d.pk]
    assert reports_api.defect_ids(site.pk, status="closed") == [other.pk]
    assert set(reports_api.defect_ids(site.pk, status="")) == {d.pk, other.pk}
