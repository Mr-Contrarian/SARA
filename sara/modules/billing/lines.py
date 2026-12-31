"""Writing billing lines at approval (stage 4 brief 4.2 to 4.4, 13.8). Runs inside the approval transaction."""
from decimal import Decimal

from sara.core.models import Asset, ClassGroup, ClientClassCode, Frequency, Round
import sara.modules.pricing.api as pricing_api
import sara.modules.returns.api as returns_api
import sara.modules.work_order_rules.api as rules_api

from .models import BillingLine

BILLED_RESULTS = ("Pass", "Fail - defect raised")


class _Codes:
    """Client codes of one contract's client, looked up once per approval."""

    def __init__(self, contract):
        self.by_class, self.by_group = {}, {}
        for c in ClientClassCode.objects.filter(client_id=contract.client_id):
            if c.asset_class_id:
                self.by_class[c.asset_class_id] = c.code
            elif c.class_group_id:
                self.by_group[c.class_group_id] = c.code
        self._top = {}

    def top_group(self, group_id):
        if group_id not in self._top:
            group = ClassGroup.objects.get(pk=group_id)
            ancestors = group.ancestors()
            self._top[group_id] = ancestors[0].pk if ancestors else group.pk
        return self._top[group_id]

    def subsystem_name(self, group_id):
        key = ("name", group_id)
        if key not in self._top:
            self._top[key] = ClassGroup.objects.get(pk=self.top_group(group_id)).name
        return self._top[key]

    def group_code(self, group_id):
        return self.by_group.get(self.top_group(group_id), "")


def _rules_with_round_numbers(round_id, rule_ids):
    """rule_info with the round's own work order numbers over the rule's (brief 2.3)."""
    rules = rules_api.rule_info(rule_ids)
    for rule_id, nums in rules_api.round_numbers(round_id).items():
        if rule_id in rules:
            rules[rule_id] = {**rules[rule_id], **nums}
    return rules


def write_asset_lines(return_id: int, round_id: int) -> int:
    """One line per billable per-asset work order link of a Pass or Fail result that has a rate (4.2)."""
    rnd = Round.objects.select_related("contract").get(pk=round_id)
    contract = rnd.contract
    results = returns_api.approved_results(return_id)
    rules = _rules_with_round_numbers(round_id, {wo["rule_id"] for r in results for wo in r["work_orders"]})
    codes = _Codes(contract)
    assets = {a.pk: a for a in Asset.objects.filter(pk__in=[r["asset_id"] for r in results])}
    written = 0
    for r in results:
        if r["result"] not in BILLED_RESULTS:
            continue
        for wo in r["work_orders"]:
            rule = rules[wo["rule_id"]]
            if not rule["billable"] or rule["billing_mode"] != "per_asset":
                continue
            rate = pricing_api.find_rate_line(
                contract.pk, "service", r["class_id"], wo["frequency_id"], r["rate_variant"])
            if rate is None:
                continue
            BillingLine.objects.create(
                kind=BillingLine.Kind.ASSET, round_id=round_id, result_id=r["result_id"],
                frequency_id=wo["frequency_id"], work_order_rule_id=wo["rule_id"], rate_line_id=rate["id"],
                contract_number=contract.number, client_wo=rule["client_wo"], contractor_wo=rule["contractor_wo"],
                asset_ref=r["asset_ref"], class_name=r["class_name"],
                subsystem_name=codes.subsystem_name(r["group_id"]),
                sor_code=rate["sor_code"], rate_description=rate["description"],
                client_group_code=codes.group_code(r["group_id"]),
                client_class_code=codes.by_class.get(r["class_id"], ""),
                client_asset_id=str(assets[r["asset_id"]].value("client_asset_id") or ""),
                frequency_code=wo["frequency_code"], rate_variant=r["rate_variant"],
                qty=Decimal("1"), unit_price=rate["unit_price"], total=rate["unit_price"])
            written += 1
    return written


def write_lump_sums(round_id: int) -> int:
    """One line per billable fixed_per_round rule among the round's work order links (4.3, 13.8)."""
    rnd = Round.objects.select_related("contract").get(pk=round_id)
    contract = rnd.contract
    results = returns_api.round_results(round_id)
    rules = _rules_with_round_numbers(round_id, {wo["rule_id"] for r in results for wo in r["work_orders"]})
    written = 0
    for rule_id in sorted(rules):
        rule = rules[rule_id]
        if not rule["billable"] or rule["billing_mode"] != "fixed_per_round":
            continue
        amount = rule["fixed_amount"] or Decimal("0")
        freq = Frequency.objects.get(pk=rule["frequency_id"])
        BillingLine.objects.create(
            kind=BillingLine.Kind.LUMP_SUM, round_id=round_id, result=None, frequency=freq,
            work_order_rule_id=rule_id, rate_line=None, contract_number=contract.number,
            client_wo=rule["client_wo"], contractor_wo=rule["contractor_wo"], frequency_code=freq.code,
            qty=Decimal("1"), unit_price=amount, total=amount)
        written += 1
    return written

