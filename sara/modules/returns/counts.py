"""Service counts for the Service summary report (stage 4a5-1 brief 4, clarification 7.14)."""
from __future__ import annotations

from datetime import date

import sara.modules.work_order_rules.api as rules_api
from sara.core.models import ClassGroup

from .models import RoundResult

NO_WORK_ORDER = "(no work order)"
SERVICED_WORDS = (RoundResult.Result.PASS, RoundResult.Result.FAIL)
NOT_TESTED_WORDS = (RoundResult.Result.NOT_TESTED_ACCESS, RoundResult.Result.NOT_TESTED_OTHER)


def service_counts(client_id: int, contract_id: int | None = None, site_ids=None, date_from: date | None = None,
                   date_to: date | None = None, *, round_id: int | None = None) -> list[dict]:
    """One dict per (site, client WO, subsystem, class, frequency): {site_id, site_code, client_wo, subsystem,
    class_name, frequency_code, frequency_months, serviced, passed, failed, not_tested}, sorted by site code, client
    WO, subsystem, class, frequency months.

    Only results of the client's sites are read; `contract_id`, `site_ids` (None or empty = every site), the date
    serviced range (a result with no date is left out when a bound is given) and `round_id` (for a customer template
    scoped to one round) narrow them. Serviced = Pass or Fail - defect raised; not tested = both not-tested words;
    Removed and New asset results count nowhere. A result with several frequencies counts once under each
    frequency's work order (the round's number, else the rule's own); a result with no work order link counts under
    `(no work order)` and frequency `-`."""
    qs = RoundResult.objects.filter(round__site__client_id=client_id)
    if contract_id:
        qs = qs.filter(round__contract_id=contract_id)
    if site_ids:
        qs = qs.filter(round__site_id__in=list(site_ids))
    if round_id:
        qs = qs.filter(round_id=round_id)
    if date_from:
        qs = qs.filter(date_serviced__gte=date_from)
    if date_to:
        qs = qs.filter(date_serviced__lte=date_to)
    qs = qs.filter(result__in=[*SERVICED_WORDS, *NOT_TESTED_WORDS]).select_related(
        "round__site", "asset__asset_class").prefetch_related("work_orders__frequency", "work_orders__rule")
    groups = {g.pk: g for g in ClassGroup.objects.all()}

    def root_name(group_id: int) -> str:
        g, seen = groups[group_id], set()
        while g.parent_id and g.parent_id in groups and g.pk not in seen:
            seen.add(g.pk)
            g = groups[g.parent_id]
        return g.name

    numbers: dict[int, dict] = {}  # round id -> its numbers, read once per round
    counts: dict[tuple, dict] = {}
    for r in qs:
        if r.round_id not in numbers:
            numbers[r.round_id] = rules_api.round_numbers(r.round_id)
        own = numbers[r.round_id]
        links = sorted(r.work_orders.all(), key=lambda w: (w.frequency.months, w.pk))
        targets = [(own[w.rule_id]["client_wo"] if w.rule_id in own else w.rule.client_wo, w.frequency.code,
                    w.frequency.months) for w in links] or [(NO_WORK_ORDER, "-", 0)]
        site, cls = r.round.site, r.asset.asset_class
        sub = root_name(cls.group_id)
        for client_wo, code, months in targets:
            key = (site.code, site.pk, client_wo, sub, cls.name, months, code)
            c = counts.get(key)
            if c is None:
                c = counts[key] = {
                    "site_id": site.pk, "site_code": site.code, "client_wo": client_wo, "subsystem": sub,
                    "class_name": cls.name, "frequency_code": code, "frequency_months": months,
                    "serviced": 0, "passed": 0, "failed": 0, "not_tested": 0}
            if r.result in SERVICED_WORDS:
                c["serviced"] += 1
                c["passed" if r.result == RoundResult.Result.PASS else "failed"] += 1
            else:
                c["not_tested"] += 1
    return [counts[k] for k in sorted(counts)]
