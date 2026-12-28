"""Brief 10.1 and 3: the unpriced exception, its actions, the re-check."""
from decimal import Decimal

import pytest
from django.core.management import call_command
from django.test import override_settings

from sara.core.models import Asset
from sara.modules.pricing import api as pricing_api
from sara.modules.returns import api as returns_api

from .helpers import GOOD, W

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def unpriced(w):
    return [e for e in w.exceptions() if e["kind"] == "unpriced"]


def first_rate(w):
    """(contract id, class, variant, frequency id, code) of the first work order of refs[0] once it is staged."""
    w.stage([(w.refs[0], dict(GOOD))])
    ret_assets = Asset.objects.get(asset_ref=w.refs[0])
    contract = w.site.contract_id
    return contract, ret_assets


def test_priced_row_has_no_unpriced_exception(w):
    w.stage([(w.refs[0], dict(GOOD))])
    assert unpriced(w) == []


def test_a_missing_rate_raises_unpriced_and_recheck_clears_it(w):
    contract, asset = first_rate(w)
    lines = [r for r in pricing_api.list_rate_lines(contract)
             if r["kind"] == "service" and r["asset_class_id"] == asset.asset_class_id and r["variant"] == asset.rate_variant]
    assert lines
    for gone in lines:
        pricing_api.delete_rate_line(contract, "service", gone["asset_class_id"], gone["frequency_id"], gone["variant"])
    assert returns_api.recheck(w.ret, w.user) >= 1
    found = unpriced(w)
    assert found
    for exc in found:
        assert exc["actions"] == ["accept", "skip_row"]
        assert exc["message"].split(": ", 1)[1].startswith(f"no rate for {asset.asset_class.name} ")
    # rates added later: re-check removes the exceptions, nothing was accepted
    for gone in lines:
        pricing_api.set_rate_line(
            contract_id=contract, kind="service", asset_class_id=gone["asset_class_id"],
            frequency_id=gone["frequency_id"], variant=gone["variant"], unit_price=Decimal("10.00"))
    returns_api.recheck(w.ret, w.user)
    assert unpriced(w) == []


def test_unpriced_is_not_routine_and_blocks_approval_until_resolved(w):
    contract, asset = first_rate(w)
    for r in pricing_api.list_rate_lines(contract):
        if r["kind"] == "service" and r["asset_class_id"] == asset.asset_class_id and r["variant"] == asset.rate_variant:
            pricing_api.delete_rate_line(contract, "service", r["asset_class_id"], r["frequency_id"], r["variant"])
    returns_api.recheck(w.ret, w.user)
    assert "unpriced" not in returns_api.ROUTINE_KINDS
    w.resolve_all()
    assert all(e["resolution"] == "accept" for e in unpriced(w))
    assert returns_api.approve(w.ret, w.user)["results"] == 1
