"""Stage 4a5-1h: a row preview on every exception (fictional data)."""
from datetime import date

import pytest
from django.core.management import call_command
from django.test import override_settings

from sara.core.models import Asset, Field
from sara.modules.returns import api
from sara.modules.returns.models import ReturnRow
from sara.modules.returns.tests.test_api import W

from .test_review_speed import _bulk, _render
from .test_screens import login, world  # noqa: F401

pytestmark = pytest.mark.django_db
FAIL = {"result": "Fail - defect raised", "tech_initials": "DT1", "date_serviced": date.today(),
        "defect_description": "bent", "defect_severity": "Critical"}
KEYS = {"asset_ref", "site_ref", "asset_class", "location", "result", "defect_description", "tech_notes",
        "defect_severity"}


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        Field.objects.create(key="site_ref", label="Site asset ref", type="text", role="site_ref",
                             audience="customer")
        for n, asset in enumerate(Asset.objects.filter(site__code="DEMO-S1").order_by("pk"), start=1):
            asset.values = {**asset.values, "site_ref": f"DS{n}"}
            asset.save()
        yield W()


def previews(ret):
    return [(e["row_id"], e["kind"], e["message"], e["preview"]) for e in api.review(ret)["exceptions"]]


def test_matched_row_preview_has_every_field(w):
    w.stage([(w.refs[0], {**FAIL, "tech_notes": " gate loose ", "tech_initials": "ZZ"})])
    asset = Asset.objects.get(asset_ref=w.refs[0])
    found = [p for _, kind, _, p in previews(w.ret) if kind == "unknown_initials"]
    assert len(found) == 1
    p = found[0]
    assert set(p) == KEYS
    assert p["asset_ref"] == asset.asset_ref and p["site_ref"] == asset.values["site_ref"]
    assert p["asset_class"] == asset.asset_class.name and " / " not in p["asset_class"]
    assert p["location"] == " / ".join(asset.location.path())
    assert p["result"] == "Fail - defect raised" and p["defect_description"] == "bent"
    assert p["tech_notes"] == "gate loose" and p["defect_severity"] == "Critical"


def test_unmatched_row_uses_the_row_cells(w):
    ghost = Asset.objects.get(asset_ref=w.refs[1])
    from django.db import connection
    with connection.cursor() as cur:  # the same datafix as test_api: take the asset off the copy
        cur.execute("DELETE FROM rounds_copyasset WHERE copy_id = %s AND asset_id = %s", [w.copy_id, ghost.pk])
    w.stage([(w.refs[1], {"result": "Pass", "tech_initials": "DT1", "date_serviced": date.today()})])
    (p,) = [p for _, kind, _, p in previews(w.ret) if kind == "unknown_asset"]
    assert p["asset_ref"] == ghost.asset_ref and p["result"] == "Pass"
    assert p["defect_description"] == "" and p["tech_notes"] == "" and p["defect_severity"] == ""


def test_corrected_row_shows_the_corrected_value(w):
    w.stage([(w.refs[0], {**FAIL, "tech_initials": "ZZ"})])
    row = ReturnRow.objects.get(return_ref_id=w.ret, asset__asset_ref=w.refs[0])
    api.correct_row(row.pk, {"defect_labour": "2 hours", "tech_notes": "fixed note"}, w.user)
    found = [p for _, kind, _, p in previews(w.ret) if kind == "unknown_initials"]
    assert found[0]["tech_notes"] == "fixed note"


def test_row_with_no_cells_has_an_empty_preview(w):
    w.stage([(w.refs[0], {**FAIL, "tech_initials": "ZZ"})])
    row = ReturnRow.objects.get(return_ref_id=w.ret, asset__asset_ref=w.refs[0])
    row.asset = None
    row.cells = {}
    row.save()
    p = api._preview(ReturnRow.objects.get(pk=row.pk), "site_ref")
    assert set(p) == KEYS and all(v == "" for v in p.values())


def test_page_shows_preview_line_cut_and_escaped(world):
    client, user = login("Coordinator")
    from .test_field import stage
    from .test_screens import GOOD
    long = "x" * 100
    ret = stage(world, [{**GOOD, "tech_initials": "ZZ", "defect_description": long, "tech_notes": "<b>hi</b>"}], user)
    html = client.get(f"/returns/{ret}/").content.decode()
    asset = ReturnRow.objects.filter(return_ref_id=ret, asset__isnull=False).first().asset
    assert (f'<div>{asset.asset_ref} · {asset.asset_class.name} · {" / ".join(asset.location.path())} · Pass</div>'
            in html)
    assert f'<div title="{long}">Defect: {"x" * 80}...</div>' in html
    assert "&lt;b&gt;hi&lt;/b&gt;" in html and "<b>hi</b>" not in html


def test_preview_queries_do_not_grow_with_exceptions(world):
    client, user = login("Coordinator")
    small = _bulk(world, user, 200)
    _, small_queries = _render(client, small)
    api.reject(small, user)
    big = _bulk(world, user, 2000)
    took, queries = _render(client, big)
    from tests.timing import limit
    assert took < limit(5) and queries <= small_queries + 5, (took, queries, small_queries)


def test_site_ref_falls_back_to_the_matched_assets_value(w):
    """Completed-import rows are matched by the site ref but keep no site-ref cell: the asset's value shows."""
    w.stage([(w.refs[0], {**FAIL, "tech_initials": "ZZ"})])
    asset = Asset.objects.get(asset_ref=w.refs[0])
    for row in ReturnRow.objects.filter(return_ref_id=w.ret):
        row.cells = {k: v for k, v in (row.cells or {}).items() if k != "site_ref"}
        row.save()
    (p,) = [p for _, kind, _, p in previews(w.ret) if kind == "unknown_initials"]
    assert p["site_ref"] == asset.values["site_ref"] and p["site_ref"].startswith("DS")
    from sara.modules.returns.views import preview_lines
    assert preview_lines(p)[0].startswith(f"{asset.asset_ref} ({p['site_ref']})")


def test_a_row_cell_beats_the_assets_value(w):
    w.stage([(w.refs[0], {**FAIL, "tech_initials": "ZZ"})])
    row = ReturnRow.objects.get(return_ref_id=w.ret, asset__asset_ref=w.refs[0])
    row.cells = {**row.cells, "site_ref": "RO77"}
    row.save()
    (p,) = [p for _, kind, _, p in previews(w.ret) if kind == "unknown_initials"]
    assert p["site_ref"] == "RO77"
