"""Brief 10.2: returns' events, and the role rules for billing lines."""
import pytest
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import override_settings

from sara.modules.returns import api as returns_api
from sara.modules.returns import events

from .helpers import GOOD, W

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


class Recorder:
    def __init__(self):
        self.returns, self.rounds = [], []
        events.return_approved.connect(self.on_return, dispatch_uid="rec-return")
        events.round_approved.connect(self.on_round, dispatch_uid="rec-round")

    def on_return(self, sender, **kw):
        self.returns.append(kw)

    def on_round(self, sender, **kw):
        self.rounds.append(kw)

    def close(self):
        events.return_approved.disconnect(dispatch_uid="rec-return")
        events.round_approved.disconnect(dispatch_uid="rec-round")


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


def test_return_approved_then_round_approved_once(w, rec):
    w.stage([(w.refs[0], dict(GOOD))])
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert rec.returns == [{"signal": events.return_approved, "return_id": w.ret, "round_id": w.round_id,
                            "user_id": w.user.pk}]
    assert len(rec.rounds) == 1 and rec.rounds[0]["round_id"] == w.round_id


def test_a_failing_receiver_rolls_the_approval_back(w):
    def boom(sender, **kw):
        raise RuntimeError("boom")

    events.return_approved.connect(boom, dispatch_uid="boom")
    try:
        w.stage([(w.refs[0], dict(GOOD))])
        w.resolve_all()
        with pytest.raises(RuntimeError):
            returns_api.approve(w.ret, w.user)
    finally:
        events.return_approved.disconnect(dispatch_uid="boom")
    assert not returns_api.round_results(w.round_id)
    assert not returns_api.approved_results(w.ret)


def test_result_dicts(w):
    w.stage([(w.refs[0], dict(GOOD))])
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    (r,) = returns_api.approved_results(w.ret)
    assert r["asset_ref"] == w.refs[0] and r["result"] == "Pass"
    assert {"result_id", "asset_id", "class_id", "class_name", "group_id", "rate_variant", "date_serviced",
            "location_path", "work_orders"} <= set(r)
    assert all({"frequency_id", "frequency_code", "rule_id"} == set(x) for x in r["work_orders"])
    assert returns_api.round_results(w.round_id) == [r]


def test_viewer_does_not_see_billing_lines(db):
    perms = {g: set(Group.objects.get(name=g).permissions.values_list("codename", flat=True))
             for g in ("Viewer", "Coordinator", "Admin")}
    assert "view_billingline" not in perms["Viewer"]
    assert "view_billingline" in perms["Coordinator"] and "view_billingline" in perms["Admin"]
    for g in perms.values():
        assert not {"add_billingline", "change_billingline", "delete_billingline"} & g
