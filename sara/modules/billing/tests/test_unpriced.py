from sara.core.tests.helpers import contract_for  # noqa: E402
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
    contract = contract_for(w.site).pk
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


# -- Brief 3.2 and 13.5: the variant in the message and in the lookup --------------------------------
def _variant_asset(w):
    """(asset, other variant) of the first variant-required asset on the sheet, with both variants priced."""
    for ref in w.refs:
        asset = Asset.objects.get(asset_ref=ref)
        if asset.asset_class.rate_variant_required and asset.rate_variant:
            variants = {r["variant"] for r in pricing_api.list_rate_lines(contract_for(w.site).pk)
                        if r["kind"] == "service" and r["asset_class_id"] == asset.asset_class_id}
            other = sorted(variants - {asset.rate_variant})
            if other:
                return asset, other[0]
    raise AssertionError("no variant asset on the demo sheet")


def _drop_variant(w, asset, variant):
    for r in pricing_api.list_rate_lines(contract_for(w.site).pk):
        if r["kind"] == "service" and r["asset_class_id"] == asset.asset_class_id and r["variant"] == variant:
            pricing_api.delete_rate_line(contract_for(w.site).pk, "service", r["asset_class_id"], r["frequency_id"], variant)


def _messages(w):
    return [e["message"].split(": ", 1)[1] for e in unpriced(w)]


def test_unpriced_message_names_the_variant_when_the_asset_has_one(w):
    asset, _ = _variant_asset(w)
    _drop_variant(w, asset, asset.rate_variant)
    w.stage([(asset.asset_ref, dict(GOOD))])
    assert f"no rate for {asset.asset_class.name} 12M ({asset.rate_variant})." in _messages(w)


def test_typed_variant_is_priced_not_the_stored_one(w):
    """Stored one variant, row typed the other, only the stored one priced: unpriced for the typed variant."""
    asset, typed = _variant_asset(w)
    _drop_variant(w, asset, typed)
    w.stage([(asset.asset_ref, {**GOOD, "rate_variant": typed})])
    assert f"no rate for {asset.asset_class.name} 12M ({typed})." in _messages(w)


def test_typed_variant_with_a_rate_is_priced_even_if_the_stored_one_is_not(w):
    """The reverse: the stored variant has no rates, the typed one does: nothing unpriced."""
    asset, typed = _variant_asset(w)
    _drop_variant(w, asset, asset.rate_variant)
    w.stage([(asset.asset_ref, {**GOOD, "rate_variant": typed})])
    assert unpriced(w) == []
