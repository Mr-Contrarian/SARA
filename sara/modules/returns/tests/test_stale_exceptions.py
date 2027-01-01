"""Stage 4a5-1f follow-up: a return staged before the stage holds exceptions of a retired kind (`unpriced`) and
`no_work_order` rows in the old wording; no page may crash on them and the first view clears them."""
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import Client, override_settings

from sara.core.tests.helpers import contract_for
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import ReturnException
from sara.modules.rounds import api as rounds_api

from .test_api import GOOD, W
from .test_not_due import keep_only

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def client(*codenames):
    user = get_user_model().objects.create(username="c" + "".join(codenames)[:20])
    for c in codenames:
        user.user_permissions.add(Permission.objects.get(codename=c))
    c = Client()
    c.force_login(user)
    return c


def three_and_six(w):
    """A 3M+6M round whose class has only a 6M rule; the return is staged and clean."""
    keep_only(w, ["6M"])
    rid = rounds_api.plan_round(w.site.pk, contract_for(w.site).pk, "T 3", ["3M", "6M"], date(2027, 4, 1), date(2027, 4, 30))
    (copy_id,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    w.round_id, w.copy_id, w.data = rid, copy_id, rounds_api.generate(copy_id)
    w.stage([(w.refs[0], dict(GOOD))])
    return rid


def plant(w, kind, text):
    row = w_row(w)
    return ReturnException.objects.create(
        return_ref_id=w.ret, row=row, kind=kind, message=f"{row.sheet} row {row.row_number}: {text}",
        actions=["accept", "skip_row"])


def w_row(w):
    from sara.modules.returns.models import ReturnRow
    return ReturnRow.objects.filter(return_ref_id=w.ret).order_by("pk").first()


def test_first_view_clears_stale_unpriced_and_old_no_work_order_rows(w):
    three_and_six(w)
    unpriced = plant(w, "unpriced", "no rate for 6M.")
    old = plant(w, "no_work_order", "no single work order rule covers 3M.")
    c = client("view_return", "change_return")
    r = c.get(f"/returns/{w.ret}/")
    assert r.status_code == 200
    assert not ReturnException.objects.filter(pk__in=[unpriced.pk, old.pk]).exists()
    assert returns_api.review(w.ret)["summary"]["exceptions_left"] == 0


def test_recheck_clears_them_too(w):
    three_and_six(w)
    plant(w, "unpriced", "no rate for 6M.")
    plant(w, "no_work_order", "no single work order rule covers 3M.")
    returns_api.recheck(w.ret, w.user)
    assert not ReturnException.objects.filter(return_ref_id=w.ret).exists()


def test_a_retired_kind_never_crashes_review_sorts_last_and_offers_skip_and_accept(w):
    three_and_six(w)
    plant(w, "unpriced", "no rate for 6M.")
    plant(w, "bad_value", "x is bad.")
    r = returns_api.review(w.ret)  # no refresh: review itself must cope
    assert [e["kind"] for e in r["exceptions"]] == ["bad_value", "unpriced"]
    assert sorted(r["exceptions"][1]["actions"]) == ["accept", "skip_row"]
    assert "no rate for 6M." in r["exceptions"][1]["message"]


def test_no_refresh_when_nothing_is_stale(w, monkeypatch):
    three_and_six(w)
    monkeypatch.setattr(returns_api, "_refresh", lambda ret: pytest.fail("refreshed"))
    assert returns_api.refresh_if_stale(w.ret, w.user) is False


def test_a_legitimate_single_frequency_no_work_order_is_not_stale(w, monkeypatch):
    rid = rounds_api.plan_round(w.site.pk, contract_for(w.site).pk, "T 4", ["6M"], date(2027, 4, 1), date(2027, 4, 30))
    (copy_id,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    w.copy_id, w.data = copy_id, rounds_api.generate(copy_id)
    keep_only(w, [])
    w.stage([(w.refs[0], dict(GOOD))], w.data)
    assert ReturnException.objects.filter(return_ref_id=w.ret, kind="no_work_order").exists()
    monkeypatch.setattr(returns_api, "_refresh", lambda ret: pytest.fail("refreshed"))
    assert returns_api.refresh_if_stale(w.ret, w.user) is False


def test_an_approved_return_with_an_accepted_unpriced_exception_renders_and_the_billing_report_runs(w):
    rid = three_and_six(w)
    returns_api.approve(w.ret, w.user)  # approved before this stage: the old row is already stored
    exc = plant(w, "unpriced", "no rate for 6M.")
    ReturnException.objects.filter(pk=exc.pk).update(resolution="accept")
    c = client("view_return", "view_billingline", "view_asset")
    page = c.get(f"/returns/{w.ret}/")
    assert page.status_code == 200
    assert c.get(f"/reports/billing/?round={rid}").status_code == 200
    assert returns_api.accepted_exceptions(rid, ["unpriced"])[0]["kind"] == "unpriced"
