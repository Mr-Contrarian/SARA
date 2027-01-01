"""Stage 4a5-1f section 2: in a round of several frequencies a frequency with no work order rule for an asset is not due
for it (no exception, no link); `no work order` stays when no frequency has a rule (once per row) and for a clash."""
import pytest
from django.core.management import call_command
from django.test import override_settings

from sara.core.tests.helpers import contract_for
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import ReturnException
from sara.modules.work_order_rules import api as rules_api

from .test_api import GOOD, W
from .test_rows_4a5_1 import evals

pytestmark = pytest.mark.django_db


@pytest.fixture
def w(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield W()


def _put(w, r, **over):
    args = dict(
        contract_id=contract_for(w.site).pk, site_id=r["site_id"], class_group_id=r["class_group_id"],
        frequency_id=r["frequency_id"], valid_from=r["valid_from"], scope_location_ids=r["scope_location_ids"],
        client_wo=r["client_wo"], contractor_wo=r["contractor_wo"], valid_to=r["valid_to"], billable=r["billable"],
        billing_mode=r["billing_mode"], fixed_amount=r["fixed_amount"])
    rules_api.upsert_rule(**{**args, **over})


def keep_only(w, codes):
    """The contract's rules, but only those of these frequencies."""
    from sara.core.models import Frequency
    keep = set(Frequency.objects.filter(code__in=codes).values_list("pk", flat=True))
    rules = rules_api.list_rules(contract_for(w.site).pk)
    rules_api.delete_site_rules(w.site.pk)
    for r in rules:
        if r["frequency_id"] in keep:
            _put(w, r)


def no_wo(w):
    return [e.message.split(": ", 1)[1] for e in ReturnException.objects.filter(return_ref_id=w.ret, kind="no_work_order")]


def test_a_frequency_with_no_rule_is_not_due_for_that_asset(w):
    keep_only(w, ["6M"])
    w.stage([(w.refs[0], dict(GOOD))])
    assert no_wo(w) == []
    r = returns_api.review(w.ret)
    assert [x["frequency"] for x in r["results"][0]["work_orders"]] == ["6M"]
    assert r["results"][0]["frequencies"] == ["6M"]  # counted at 6M only


def test_no_rule_for_any_frequency_is_one_exception_per_row_naming_the_frequencies(w):
    keep_only(w, [])
    w.stage([(w.refs[0], dict(GOOD))])
    assert no_wo(w) == ["no work order rule covers this asset for 6M or 12M."]
    e = w.exc("no_work_order")
    assert set(e["actions"]) == {"accept", "skip_row"}


def test_accepting_it_keeps_todays_effect_the_row_counts_at_the_rounds_frequencies(w):
    keep_only(w, [])
    w.stage([(w.refs[0], dict(GOOD))])
    e = w.exc("no_work_order")
    returns_api.resolve(e["id"], "accept", w.user)
    ev = evals(w.ret)[w.refs[0]]
    assert ev.work_orders == []
    r = returns_api.review(w.ret)
    assert r["results"][0]["frequencies"] == ["6M", "12M"] and r["results"][0]["work_orders"] == []


def test_two_rules_for_one_frequency_still_clash(w, monkeypatch):
    """A clash cannot be saved through the rules api, so the matcher is made to answer two ids for 6M."""
    from sara.modules.returns import evaluate

    real = rules_api.rule_matcher

    def clashing(site_id, contract_id):
        m = real(site_id, contract_id)
        original = m.matching

        def matching(class_id, freq_id, *a, **k):
            ids = list(original(class_id, freq_id, *a, **k))
            return ids * 2 if ids and freq_id == rules_api_six() else ids

        m.matching = matching
        return m

    from sara.core.models import Frequency
    six = Frequency.objects.get(code="6M").pk
    rules_api_six = lambda: six  # noqa: E731
    monkeypatch.setattr(evaluate.rules_api, "rule_matcher", clashing)
    w.stage([(w.refs[0], dict(GOOD))])
    assert no_wo(w) == ["no single work order rule covers 6M."]


def test_a_single_frequency_round_with_no_rule_is_still_the_exception(w):
    from datetime import date
    from sara.modules.rounds import api as rounds_api

    rid = rounds_api.plan_round(w.site.pk, contract_for(w.site).pk, "T 2", ["6M"], date(2027, 4, 1), date(2027, 4, 30))
    (copy_id,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
    w.copy_id, w.data = copy_id, rounds_api.generate(copy_id)
    keep_only(w, [])
    w.stage([(w.refs[0], dict(GOOD))], w.data)
    assert no_wo(w) == ["no single work order rule covers 6M."]


def test_supersede_is_unchanged_with_no_rule_at_all(w):
    contract = contract_for(w.site)
    contract.multi_frequency_rule = contract.MultiFrequencyRule.SUPERSEDE
    contract.save()
    keep_only(w, [])
    w.stage([(w.refs[0], dict(GOOD))])
    assert no_wo(w) == ["no single work order rule covers 12M."]  # the highest frequency is the target
