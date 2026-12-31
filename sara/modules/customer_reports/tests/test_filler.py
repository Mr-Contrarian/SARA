"""Template + data -> filled package, through the api (brief 3, 10.6, 10.18)."""
from datetime import date

import pytest
from django.contrib.auth import get_user_model

from sara.core.models import AuditEntry
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.customer_reports import api, filler
from sara.modules.customer_reports.models import TemplateColumn, TemplateFill, TemplateHeaderCell

from .helpers import make_template
from .pkg_helpers import build_package, read_parts

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def register_template(client, **kw):
    tpl = make_template(client=client, kind="asset_register", data=build_package(), first_data_row=5, **kw)
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    TemplateColumn.objects.create(template=tpl, letter="B", source_key="class")
    TemplateColumn.objects.create(template=tpl, letter="D", source_key="level1", output_type="number")
    TemplateHeaderCell.objects.create(template=tpl, cell="B2", source_key="site_code")
    return tpl


def test_fill_through_api_writes_rows_audit_and_report():
    contract = make_contract()
    site = make_site(contract)
    assets = [make_asset(site) for _ in range(5)]
    tpl = register_template(site.client)
    user = get_user_model().objects.create_user("filler", password="x")
    blob, report = api.fill(tpl.pk, {"site_id": site.pk}, user=user)
    sheet = read_parts(blob)["xl/worksheets/sheet2.xml"].decode()
    for a in assets:
        assert f"<t>{a.asset_ref}</t>" in sheet
    assert f"<t>{site.code}</t>" in sheet
    assert report["rows_written"] == 5 and report["table"] == "T: A4:D7 -> A4:D9"
    assert report["file_name"] == f"{tpl.name.replace(' ', '-')}_{site.code}_{date.today().isoformat()}.xlsx"
    # level1 "B1" is not a number: not written, listed once per row
    assert [i["reason"] for i in report["issues"]] == ["not a number"] * 5
    assert report["issues"][0]["column"] == "D" and report["issues"][0]["value"] == "B1"
    fill = TemplateFill.objects.get()
    assert fill.template_id == tpl.pk and fill.template_version == tpl.version and fill.user == user
    assert fill.scope == {"site_id": site.pk} and fill.report["rows_written"] == 5
    assert AuditEntry.objects.filter(model="customer_reports.TemplateFill", action="create").exists()


def test_scope_of_another_client_is_refused():
    site = make_site(make_contract())
    tpl = register_template(make_contract().client)
    with pytest.raises(api.FillRefused, match="another client"):
        api.fill(tpl.pk, {"site_id": site.pk})
    assert not TemplateFill.objects.exists()


def test_unknown_template_is_refused():
    with pytest.raises(api.FillRefused):
        api.fill(0, {})


def test_typed_values():
    assert filler.typed("a", "text") == (("text", "a"), "")
    assert filler.typed("  ", "text") == (None, "")
    assert filler.typed("Good", "text", {"Good": "G"}) == (("text", "G"), "")
    assert filler.typed(" Good ", "text", {" Good": "G"}) == (("text", "G"), "")  # both sides stripped
    assert filler.typed("3.50", "number") == (("num", "3.50"), "")
    assert filler.typed("x", "number") == (None, "not a number")
    assert filler.typed("NaN", "number") == (None, "not a number")
    assert filler.typed(date(1900, 1, 1), "date") == (("num", "2"), "")
    assert filler.typed("2026-12-31", "date") == (("num", "46387"), "")
    assert filler.typed("nope", "date") == (None, "not a date")
    assert filler.typed("a\x01b\tc\r", "text") == (("text", "ab\tc"), "control characters removed")
    value, issue = filler.typed("x" * 32768, "text")
    assert value is None and "32767" in issue


def test_fixed_text_and_unmapped_columns():
    site = make_site(make_contract())
    make_asset(site)
    tpl = register_template(site.client)
    TemplateColumn.objects.filter(template=tpl, letter="D").delete()
    TemplateColumn.objects.create(template=tpl, letter="D", fixed_text="Yes")
    TemplateColumn.objects.create(template=tpl, letter="F")  # no source: nothing written
    blob, report = api.fill(tpl.pk, {"site_id": site.pk})
    sheet = read_parts(blob)["xl/worksheets/sheet2.xml"].decode()
    assert "<t>Yes</t>" in sheet and report["issues"] == []
    assert 'r="F5"' not in sheet.replace('r="F5"/>', "")  # F5 was never present nor written


def test_delete_client_templates_removes_files():
    tpl = register_template(make_contract().client)
    path = tpl.file.path
    assert api.delete_client_templates(tpl.client_id) == 1
    import os
    assert not os.path.exists(path)
