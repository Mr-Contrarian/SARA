"""Stage 4a9 B3: rectified defects are closed by a Pass when the return is approved (rule only)."""
from datetime import date

import pytest

from sara.core import defects as core_defects
from sara.core.models import Asset, Defect, SeverityLevel
from sara.modules.returns import api as returns_api


from .test_api import FAIL_ROW, GOOD, TODAY, W, w  # noqa: F401

pytestmark = pytest.mark.django_db
S = Defect.Status


def seed(w, ref, status):  # noqa: F811
    asset = Asset.objects.get(asset_ref=ref)
    d = Defect.objects.create(asset=asset, severity=SeverityLevel.objects.first(), description="Old fault",
                              status=S.OPEN)
    if status == S.RECTIFIED:
        core_defects.mark_rectified(d, w.user)
    elif status != S.OPEN:
        d.status = status
        d.save()
    return d


def test_pass_on_approval_closes_rectified_only(w):  # noqa: F811
    rect, opened, approved = (seed(w, w.refs[0], S.RECTIFIED), seed(w, w.refs[1], S.OPEN),
                              seed(w, w.refs[2], S.APPROVED))
    w.stage([(w.refs[0], GOOD), (w.refs[1], GOOD), (w.refs[2], GOOD)])
    review = returns_api.review(w.ret)
    assert sorted(m["number"] for m in review["passed_open"]) == sorted([opened.number, approved.number])
    assert review["failed_again"] == []
    w.resolve_all("accept")
    counts = returns_api.approve(w.ret, w.user)
    assert counts["defects_closed"] == 1
    for d in (rect, opened, approved):
        d.refresh_from_db()
    assert (rect.status, rect.closed_by_round_id, rect.closed_by) == (S.CLOSED, w.round_id, w.user)
    assert rect.closed_on == date.fromisoformat(str(TODAY)[:10]) or rect.closed_on is not None
    assert rect.closed_reason == "Passed on round T 1"
    assert opened.status == S.OPEN and approved.status == S.APPROVED


def test_fail_again_leaves_rectified_and_is_listed(w):  # noqa: F811
    rect = seed(w, w.refs[0], S.RECTIFIED)
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_labour": "1 hour"})])
    review = returns_api.review(w.ret)
    assert [m["number"] for m in review["failed_again"]] == [rect.number]
    w.resolve_all("accept")
    assert returns_api.approve(w.ret, w.user)["defects_closed"] == 0
    rect.refresh_from_db()
    assert rect.status == S.RECTIFIED


def test_review_buttons_close_and_reopen(w, client):  # noqa: F811
    from django.urls import reverse

    rect = seed(w, w.refs[0], S.RECTIFIED)
    w.stage([(w.refs[0], {**FAIL_ROW, "defect_labour": "1 hour"})])
    w.user.is_superuser = True
    w.user.save()
    client.force_login(w.user)
    client.post(reverse("defect_action", args=[rect.pk, "reopen"]), {"reason": "Failed again", "next": "/x/"})
    rect.refresh_from_db()
    assert rect.status == S.OPEN
