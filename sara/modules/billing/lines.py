"""Writing billing lines at approval (stage 4 brief 4.2 to 4.4, 13.8). Runs inside the approval transaction.

Also Price again (4a5-1f brief 1): a link with no rate at approval is billed later, once, by the same writer."""
from decimal import Decimal

from django.db import transaction

from sara.core import fields as core_fields
from sara.core.audit import acting, write_created
from sara.core.models import Asset, AuditEntry, ClassGroup, ClientClassCode, Frequency, Round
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


class _Links:
    """The billable per-asset work order links of some Pass or Fail results, with what a line needs."""

    def __init__(self, round_id: int, results: list[dict]):
        self.round_id = round_id
        self.contract = Round.objects.select_related("contract").get(pk=round_id).contract
        self.results = [r for r in results if r["result"] in BILLED_RESULTS]
        self.rules = _rules_with_round_numbers(
            round_id, {wo["rule_id"] for r in self.results for wo in r["work_orders"]})
        self.codes = _Codes(self.contract)
        self.assets = {a.pk: a for a in Asset.objects.filter(pk__in=[r["asset_id"] for r in self.results])}
        keys = core_fields.role_keys()  # once: each asset's value() would otherwise look its field up again
        for a in self.assets.values():
            a._role_keys = keys
        self._rates = {}

    def __iter__(self):
        for r in self.results:
            for wo in r["work_orders"]:
                rule = self.rules[wo["rule_id"]]
                if rule["billable"] and rule["billing_mode"] == "per_asset":
                    yield r, wo, rule

    def rate(self, r, wo):
        key = (r["class_id"], wo["frequency_id"], r["rate_variant"])
        if key not in self._rates:  # a class and frequency have one rate: looked up once, not per row
            self._rates[key] = pricing_api.find_rate_line(self.contract.pk, "service", *key)
        return self._rates[key]

    def write(self, r, wo, rule, rate) -> None:
        """The one writer of an asset line: approval and Price again both come here."""
        self.build(r, wo, rule, rate).save()

    def build(self, r, wo, rule, rate) -> BillingLine:
        return BillingLine(
            kind=BillingLine.Kind.ASSET, round_id=self.round_id, result_id=r["result_id"],
            frequency_id=wo["frequency_id"], work_order_rule_id=wo["rule_id"], rate_line_id=rate["id"],
            contract_number=self.contract.number, client_wo=rule["client_wo"], contractor_wo=rule["contractor_wo"],
            asset_ref=r["asset_ref"], class_name=r["class_name"],
            subsystem_name=self.codes.subsystem_name(r["group_id"]),
            sor_code=rate["sor_code"], rate_description=rate["description"],
            client_group_code=self.codes.group_code(r["group_id"]),
            client_class_code=self.codes.by_class.get(r["class_id"], ""),
            client_asset_id=str(self.assets[r["asset_id"]].value("client_asset_id") or ""),
            frequency_code=wo["frequency_code"], rate_variant=r["rate_variant"],
            qty=Decimal("1"), unit_price=rate["unit_price"], total=rate["unit_price"])


def write_asset_lines(return_id: int, round_id: int) -> int:
    """One line per billable per-asset work order link of a Pass or Fail result that has a rate (4.2)."""
    links = _Links(round_id, returns_api.approved_results(return_id))
    built = []
    for r, wo, rule in links:
        rate = links.rate(r, wo)
        if rate is not None:
            built.append(links.build(r, wo, rule, rate))
    BillingLine.objects.bulk_create(built, batch_size=500)  # one block of lines and one of audit entries (4a12 D)
    write_created(built, user=acting.get())
    return len(built)


def _unpriced(round_id: int):
    """(links, [(result, wo, rule)]) of the round's links with no asset line for (result, frequency)."""
    links = _Links(round_id, returns_api.round_results(round_id))
    billed = set(BillingLine.objects.filter(round_id=round_id, kind=BillingLine.Kind.ASSET).values_list(
        "result_id", "frequency_id"))
    return links, [(r, wo, rule) for r, wo, rule in links if (r["result_id"], wo["frequency_id"]) not in billed]


def unpriced_links(round_id: int) -> list[dict]:
    """Billable per-asset links of the round's approved Pass/Fail results with no asset line (4a5-1f brief 1.3)."""
    out = []
    for r, wo, rule in _unpriced(round_id)[1]:
        variant = r["rate_variant"]
        out.append({
            "result_id": r["result_id"], "asset_ref": r["asset_ref"], "class_name": r["class_name"],
            "frequency_code": wo["frequency_code"], "rate_variant": variant, "client_wo": rule["client_wo"],
            "reason": f"No rate for {r['class_name']} {wo['frequency_code']}" + (f" ({variant})" if variant else "")})
    return out


def price_again(round_id: int, user=None) -> int:
    """Write the line of every unpriced link that now has a rate, as approval would; returns the number written.
    Existing lines are never touched; the (result, frequency) unique constraint is the last guard."""
    links, missing = _unpriced(round_id)
    written = 0
    with transaction.atomic():
        for r, wo, rule in missing:
            rate = links.rate(r, wo)
            if rate is None:
                continue
            links.write(r, wo, rule, rate)
            written += 1
        if written:
            AuditEntry.objects.create(
                user=user, action=AuditEntry.Action.UPDATE, model="billing.Round", object_id=str(round_id),
                before=None, after={"note": f"Priced again: {written} line(s)"})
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
