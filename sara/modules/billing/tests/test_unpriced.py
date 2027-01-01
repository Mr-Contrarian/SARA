"""Stage 4a5-1f brief 1: unpriced is billing's, not review's. No review exception, a computed list of links with no
rate (`unpriced_links`), and Price again (`price_again`) which bills them once rates exist, never twice."""
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.test import Client, override_settings

from sara.core.models import Asset, AuditEntry
from sara.core.tests.helpers import contract_for
from sara.modules.billing import api as billing_api
from sara.modules.billing.models import BillingLine
from sara.modules.pricing import api as pricing_api
from sara.modules.returns import api as returns_api

from .helpers import GOOD, W
from .test_lines import set_rules

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def unpriced(w):
    return [e for e in w.exceptions() if e["kind"] == "unpriced"]


def drop_rates(w, asset):
    """Delete the asset's class/variant service rates; returns them so a test can put them back."""
    contract = contract_for(w.site).pk
    gone = [r for r in pricing_api.list_rate_lines(contract)
            if r["kind"] == "service" and r["asset_class_id"] == asset.asset_class_id and r["variant"] == asset.rate_variant]
    assert gone
    for r in gone:
        pricing_api.delete_rate_line(contract, "service", r["asset_class_id"], r["frequency_id"], r["variant"])
    return gone


def restore(w, gone, price="10.00"):
    for r in gone:
        pricing_api.set_rate_line(
            contract_id=contract_for(w.site).pk, kind="service", asset_class_id=r["asset_class_id"],
            frequency_id=r["frequency_id"], variant=r["variant"], unit_price=Decimal(price))


def approved_without_rates(w, ref=None):
    """Approve one row with its class's rates removed; returns (asset, the removed rates)."""
    asset = Asset.objects.get(asset_ref=ref or w.refs[0])
    w.stage([(asset.asset_ref, dict(GOOD))])
    gone = drop_rates(w, asset)
    returns_api.recheck(w.ret, w.user)
    assert unpriced(w) == []  # no review exception for a missing rate
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    return asset, gone


def test_priced_row_has_no_unpriced_exception(w):
    w.stage([(w.refs[0], dict(GOOD))])
    assert unpriced(w) == []


def test_a_missing_rate_raises_no_exception_and_does_not_block_approval(w):
    w.stage([(w.refs[0], dict(GOOD))])
    drop_rates(w, Asset.objects.get(asset_ref=w.refs[0]))
    returns_api.recheck(w.ret, w.user)
    assert "unpriced" not in {e["kind"] for e in w.exceptions()}
    w.resolve_all()
    assert returns_api.approve(w.ret, w.user)["results"] == 1


def test_approval_writes_no_line_for_the_unpriced_link_and_unpriced_links_lists_it(w):
    asset, gone = approved_without_rates(w)
    assert not BillingLine.objects.filter(asset_ref=asset.asset_ref).exists()
    links = billing_api.unpriced_links(w.round_id)
    assert len(links) == len(gone) >= 1
    assert {x["asset_ref"] for x in links} == {asset.asset_ref}
    assert set(links[0]) == {"result_id", "asset_ref", "class_name", "frequency_code", "rate_variant", "client_wo", "reason"}
    suffix = f" ({asset.rate_variant})" if asset.rate_variant else ""
    for x in links:
        assert x["reason"] == f"No rate for {asset.asset_class.name} {x['frequency_code']}{suffix}"


def test_unpriced_reason_names_the_variant_when_the_asset_has_one(w):
    variant_refs = [ref for ref in w.refs if Asset.objects.get(asset_ref=ref).rate_variant]
    assert variant_refs, "no variant asset on the demo sheet"
    asset, gone = approved_without_rates(w, variant_refs[0])
    reasons = [x["reason"] for x in billing_api.unpriced_links(w.round_id)]
    assert reasons and all(x.endswith(f" ({asset.rate_variant})") for x in reasons)


def test_price_again_adds_only_the_newly_priced_and_twice_adds_nothing(w):
    asset, gone = approved_without_rates(w)
    before = len(billing_api.unpriced_links(w.round_id))
    assert before >= 2
    assert billing_api.price_again(w.round_id) == 0  # still no rates
    restore(w, gone[:1])  # one frequency gets its rate back
    assert billing_api.price_again(w.round_id, w.user) == 1
    assert len(billing_api.unpriced_links(w.round_id)) == before - 1
    assert billing_api.price_again(w.round_id) == 0
    assert BillingLine.objects.filter(asset_ref=asset.asset_ref).count() == 1
    note = AuditEntry.objects.filter(model="billing.Round", object_id=str(w.round_id)).get()
    assert note.after == {"note": "Priced again: 1 line(s)"} and note.user == w.user
    restore(w, gone[1:])
    assert billing_api.price_again(w.round_id) == before - 1
    assert billing_api.unpriced_links(w.round_id) == []


def test_price_again_writes_the_line_as_approval_does(w):
    asset, gone = approved_without_rates(w)
    link = billing_api.unpriced_links(w.round_id)[0]
    restore(w, gone, "12.50")
    billing_api.price_again(w.round_id)
    line = BillingLine.objects.get(asset_ref=asset.asset_ref, frequency_code=link["frequency_code"])
    assert (line.kind, line.qty, line.unit_price, line.total) == ("asset", Decimal("1"), Decimal("12.50"), Decimal("12.50"))
    assert (line.client_wo, line.class_name, line.rate_variant, line.result_id) == (
        link["client_wo"], link["class_name"], link["rate_variant"], link["result_id"])
    assert line.contract_number and line.rate_line_id and line.subsystem_name


def test_price_again_never_touches_exported_lines(w):
    first = Asset.objects.get(asset_ref=w.refs[0])
    other = next((r for r in w.refs if Asset.objects.get(asset_ref=r).asset_class_id != first.asset_class_id), None)
    assert other, "demo sheet has one class only"
    w.stage([(w.refs[0], dict(GOOD)), (other, dict(GOOD))])
    gone = drop_rates(w, first)
    returns_api.recheck(w.ret, w.user)
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert billing_api.mark_exported(w.round_id) >= 1
    stamped = dict(BillingLine.objects.values_list("pk", "exported_at"))
    restore(w, gone)
    assert billing_api.price_again(w.round_id) >= 1
    for pk, at in stamped.items():
        assert BillingLine.objects.get(pk=pk).exported_at == at
    assert BillingLine.objects.filter(exported_at__isnull=True).exists()


@pytest.mark.parametrize("changes", [{"billable": False},
                                     {"billing_mode": "fixed_per_round", "fixed_amount": Decimal("250.00")}])
def test_non_billable_and_fixed_rules_are_never_unpriced(w, changes):
    set_rules(w, **changes)
    w.stage([(w.refs[0], dict(GOOD))])
    drop_rates(w, Asset.objects.get(asset_ref=w.refs[0]))
    returns_api.recheck(w.ret, w.user)
    w.resolve_all()
    returns_api.approve(w.ret, w.user)
    assert billing_api.unpriced_links(w.round_id) == []


# -- the Billing Report page ------------------------------------------------------------------------
def _client(username, *perms):
    user = get_user_model().objects.create(username=username)
    for codename in perms:
        user.user_permissions.add(Permission.objects.get(codename=codename))
    c = Client()
    c.force_login(user)
    return c


def test_report_lists_the_links_and_the_button_follows_permissions(w):
    approved_without_rates(w)
    url = f"/reports/billing/?round={w.round_id}"
    both = _client("both", "view_billingline", "change_return", "view_asset")
    page = both.get(url).content.decode()
    assert "No rate for " in page and ">Price again<" in page
    assert "Accepted without a rate" not in page
    viewer = _client("viewer", "view_billingline", "view_asset")
    assert ">Price again<" not in viewer.get(url).content.decode()
    assert viewer.post("/reports/billing/", {"round": w.round_id}).status_code == 403


def test_price_again_message_and_the_button_goes_when_nothing_is_listed(w):
    asset, gone = approved_without_rates(w)
    restore(w, gone[:1])
    c = _client("both", "view_billingline", "change_return", "view_asset")
    page = c.post("/reports/billing/", {"round": w.round_id}, follow=True).content.decode()
    left = len(billing_api.unpriced_links(w.round_id))
    assert f"Priced again: 1 line(s) added; {left} still without a rate." in page
    restore(w, gone[1:])
    c.post("/reports/billing/", {"round": w.round_id})
    page = c.get(f"/reports/billing/?round={w.round_id}").content.decode()
    assert ">Price again<" not in page and "No rate for " not in page
