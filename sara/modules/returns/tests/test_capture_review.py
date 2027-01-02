"""Stage 4a9 A3: the review counts the assets a return captures and lists those still missing something."""
import pytest

from sara.core import fields as core_fields
from sara.core.models import Asset, ClientClassCode, Field
from sara.modules.returns import api as returns_api

from .test_api import GOOD, W, w  # noqa: F401

pytestmark = pytest.mark.django_db


def test_review_counts_captured_and_lists_still_missing(w):  # noqa: F811
    serial = core_fields.field_for_role("serial").key
    Field.objects.filter(role="serial", active=True).update(capture_on_site=True)  # 4a12 A2: only flagged fields
    assets = [Asset.objects.get(asset_ref=r) for r in w.refs[:2]]
    for a in assets:
        ClientClassCode.objects.update_or_create(
            client=a.site.client, asset_class=a.asset_class, defaults={"code": "Z", "serial_required": True})
        a.values = {k: v for k, v in (a.values or {}).items() if k != serial}
        a.save()
    w.stage([(assets[0].asset_ref, {**GOOD, serial: "SN-1"}), (assets[1].asset_ref, {**GOOD})])
    review = returns_api.review(w.ret)
    assert review["summary"]["captured"] == 1
    assert [m["asset_ref"] for m in review["still_missing"]] == [assets[1].asset_ref]
    assert "Serial" in review["still_missing"][0]["missing"]
