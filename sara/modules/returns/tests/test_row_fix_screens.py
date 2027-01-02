"""Stage 4a5-1e sections 2 and 4: the fix forms on the review page, their messages, permission, speed (fictional)."""
import time
from datetime import date

import pytest
from django.urls import reverse

from sara.core.models import AuditEntry
from sara.modules.returns import api
from sara.modules.returns.models import ReturnException, ReturnRow

from .test_row_fix import FAIL, LABOUR_MSG, exc_of, row_of, w  # noqa: F401
from .test_screens import login

pytestmark = pytest.mark.django_db


def page(client, w):
    return client.get(reverse("returns:return_detail", args=[w.ret]))


def post(client, name, w, row, **data):
    return client.post(reverse(f"returns:{name}", args=[w.ret, row.pk]), data, follow=True)


def messages_of(resp):
    return [str(m) for m in resp.context["messages"]]


def test_fix_forms_show_on_the_page(w):
    client, _ = login("Coordinator")
    w.stage([(w.refs[0], FAIL), (w.refs[1], FAIL),
             (w.refs[2], {**FAIL, "defect_severity": "Enormous", "defect_labour": "1 hour"})])
    html = page(client, w).content.decode()
    e = exc_of(w, 0)
    assert reverse("returns:correct", args=[w.ret, row_of(w, 0).pk]) in html
    assert reverse("returns:no_access", args=[w.ret, row_of(w, 0).pk]) in html
    assert 'name="v_defect_labour"' in html and 'name="v_defect_needs_inspection"' in html  # the two-column finding
    assert "Also apply to 1 like this" in html and "Change to no access" in html and "Save value" in html
    assert '<select name="v_defect_severity">' in html  # the bad severity: a select of the contract's levels
    assert e.pk and "Labour required" in html


def test_correct_and_no_access_messages_and_history(w):
    client, _ = login("Coordinator")
    w.stage([(w.refs[0], {**FAIL, "defect_description": "No access to cell"}),
             (w.refs[1], {**FAIL, "defect_description": "No access to cell"}),
             (w.refs[2], FAIL)])
    first = exc_of(w, 0)
    resp = post(client, "correct", w, row_of(w, 2), v_defect_labour="2 hours")
    assert "Saved: 1 row(s) changed." in messages_of(resp)
    resp = post(client, "no_access", w, row_of(w, 0), apply_to_similar="1", apply_to_similar_of=first.pk)
    assert "Changed to no access: 2 row(s)." in messages_of(resp)
    html = resp.content.decode()
    assert f"Row {row_of(w, 0).row_number}: Result &#x27;Fail - defect raised&#x27; -&gt; &#x27;Not tested - no access&#x27;" in html
    assert "Labour required" in html  # a history line of the correction


def test_refusals_show_as_page_errors_and_save_nothing(w):
    client, _ = login("Coordinator")
    w.stage([(w.refs[0], FAIL), (w.refs[1], {"result": "Pass", "tech_initials": "DT1", "date_serviced": date.today()})])
    row, other = row_of(w, 0), row_of(w, 1)
    before = dict(row.cells)
    assert "Give a value to save." in messages_of(post(client, "correct", w, row, v_defect_labour=""))
    resp = post(client, "correct", w, row, v_t_amps="lots")
    assert any("Amps" in m for m in messages_of(resp))
    resp = post(client, "correct", w, row, v_nope="x")
    assert "nope is not a column of this return." in messages_of(resp)
    resp = post(client, "no_access", w, other)
    assert "Only a failed row can be changed to no access." in messages_of(resp)
    row.refresh_from_db()
    assert row.cells == before
    assert post(client, "correct", w, ReturnRow(pk=10**9)).status_code == 404


def test_viewer_cannot_and_staged_only(w):
    viewer, _ = login("Viewer")
    w.stage([(w.refs[0], FAIL)])
    row = row_of(w, 0)
    url = reverse("returns:correct", args=[w.ret, row.pk])
    assert viewer.post(url, {"v_defect_labour": "1"}).status_code in (302, 403)
    row.refresh_from_db()
    assert "defect_labour" not in row.cells
    coord, user = login("Coordinator")
    api.reject(w.ret, user)
    resp = post(coord, "correct", w, row, v_defect_labour="1")
    assert any("already rejected" in m for m in messages_of(resp))
    assert "Change to no access" not in page(coord, w).content.decode()


def test_apply_to_similar_over_60_rows_is_fast(w):
    client, user = login("Coordinator")
    w.stage([(w.refs[0], {**FAIL, "defect_description": "No access"})])
    base = row_of(w, 0)
    e = exc_of(w, 0)
    ReturnRow.objects.bulk_create([
        ReturnRow(return_ref_id=w.ret, sheet=base.sheet, row_number=1000 + i, asset=base.asset, cells=dict(base.cells),
                  checksum_ok=base.checksum_ok, kind=base.kind) for i in range(900)])
    api._refresh(api.Return.objects.get(pk=w.ret))
    assert ReturnException.objects.filter(return_ref_id=w.ret).count() > 900
    t = time.monotonic()
    resp = post(client, "no_access", w, base, apply_to_similar="1", apply_to_similar_of=e.pk)
    took = time.monotonic() - t
    from tests.timing import limit
    assert took < limit(5), took
    assert any(m.startswith("Changed to no access: ") for m in messages_of(resp))
    t = time.monotonic()
    page(client, w)
    assert time.monotonic() - t < limit(5)
