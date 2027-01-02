"""Stage 4a9 B1: the defect lifecycle transitions, their audit (who and when) and the D<id> number."""
import datetime

import pytest
from django.contrib.auth import get_user_model

from sara.core import defects
from sara.core.models import AuditEntry, Defect, Round, SeverityLevel, SeverityScale
from sara.core.tests.helpers import make_asset, make_contract

pytestmark = pytest.mark.django_db
S = Defect.Status


@pytest.fixture
def user():
    return get_user_model().objects.create_user("coord", password="pw")


def raised(status=S.OPEN):
    a = make_asset()
    level = SeverityLevel.objects.create(scale=SeverityScale.objects.create(name="LC scale"), rank=1, name="Major")
    return Defect.objects.create(asset=a, description="Lens cracked", severity=level, status=status)


def test_number_is_d_id():
    d = raised()
    assert d.number == f"D{d.pk}" == defects.number(d.pk)


@pytest.mark.parametrize("start", [S.OPEN, S.QUOTED, S.APPROVED])
def test_mark_rectified_from_open_quoted_approved_records_date_user_note_and_audit(user, start):
    d = raised(start)
    defects.mark_rectified(d, user, on=datetime.date(2027, 1, 5), note="Replaced lens")
    d.refresh_from_db()
    assert (d.status, d.rectified_on, d.rectified_by, d.rectified_note) == (
        S.RECTIFIED, datetime.date(2027, 1, 5), user, "Replaced lens")
    entry = AuditEntry.objects.filter(model="core.Defect", object_id=str(d.pk)).latest("id")
    assert entry.user == user and entry.after["status"] == "rectified" and entry.before["status"] == start


def test_rectified_date_defaults_to_today(user):
    d = defects.mark_rectified(raised(), user)
    assert d.rectified_on is not None


@pytest.mark.parametrize("start", [S.RECTIFIED, S.CLOSED])
def test_cannot_rectify_a_rectified_or_closed_defect(user, start):
    with pytest.raises(defects.DefectError):
        defects.mark_rectified(raised(start), user)


def test_mark_many_skips_the_ones_that_cannot(user):
    good, bad = raised(), raised(S.CLOSED)
    marked, skipped = defects.mark_rectified_many([good.pk, bad.pk], user)
    assert [m.pk for m in marked] == [good.pk] and len(skipped) == 1


def test_reopen_needs_a_reason_and_only_from_rectified(user):
    d = defects.mark_rectified(raised(), user)
    with pytest.raises(defects.DefectError):
        defects.reopen(d, user, reason=" ")
    with pytest.raises(defects.DefectError):
        defects.reopen(raised(), user, reason="x")
    defects.reopen(d, user, reason="Still leaking")
    d.refresh_from_db()
    assert d.status == S.OPEN and d.rectified_on is None and "Still leaking" in d.rectified_note
    assert AuditEntry.objects.filter(model="core.Defect", object_id=str(d.pk)).latest("id").user == user


@pytest.mark.parametrize("start", [S.OPEN, S.QUOTED, S.APPROVED, S.RECTIFIED])
def test_close_from_any_status_needs_a_reason(user, start):
    d = raised(start)
    with pytest.raises(defects.DefectError):
        defects.close(d, user, reason="")
    defects.close(d, user, reason="Closed without rectification", on=datetime.date(2027, 2, 1))
    d.refresh_from_db()
    assert (d.status, d.closed_by, d.closed_on, d.closed_reason) == (
        S.CLOSED, user, datetime.date(2027, 2, 1), "Closed without rectification")
    with pytest.raises(defects.DefectError):
        defects.close(d, user, reason="again")


def test_close_by_pass_records_round_and_serviced_date(user):
    d = defects.mark_rectified(raised(), user)
    rnd = Round.objects.create(site=d.asset.site, contract=make_contract(),
                               period_label="2027-Q1")
    defects.close_by_pass(d, user, serviced_on=datetime.date(2027, 3, 3), round_=rnd)
    d.refresh_from_db()
    assert (d.closed_on, d.closed_by_round, d.closed_reason) == (datetime.date(2027, 3, 3), rnd, "Passed on round 2027-Q1")
    with pytest.raises(defects.DefectError):
        defects.close_by_pass(raised(), user, serviced_on=datetime.date(2027, 3, 3), round_=rnd)
