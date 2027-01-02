"""Public interface of Work Order Rules."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from sara.core.locations import covers
from sara.core.models import Asset, AssetClass, ClassGroup, Location, Site

from .models import RoundWorkOrder, WorkOrderRule
from .overlap import ranges_intersect, scopes_intersect  # noqa: F401  (re-exported)


def upsert_rule(
    *, contract_id: int, site_id: int, class_group_id: int, frequency_id: int, valid_from: date,
    scope_location_ids: list[int] | None = None, client_wo: str = "",
    contractor_wo: str = "", valid_to: date | None = None, billable: bool = True,
    billing_mode: str = "per_asset", fixed_amount: Decimal | None = None,
) -> int:
    """Create the rule, or update the one with the same site, class group, frequency, scope and
    valid_from. The rule is validated (overlap included); ValidationError on a clash. Returns its id.
    `scope_location_ids` are scope nodes of the site; blank means the whole site."""
    ids = sorted(set(scope_location_ids or []))
    nodes = list(Location.objects.filter(pk__in=ids))
    if len(nodes) != len(ids):
        raise ValidationError({"scope_locations": "Unknown location in the scope."})
    existing = [
        r for r in WorkOrderRule.objects.filter(
            contract_id=contract_id, site_id=site_id, class_group_id=class_group_id, frequency_id=frequency_id,
            valid_from=valid_from,
        )
        if sorted(r.scope_locations.values_list("pk", flat=True)) == ids
    ]
    rule = existing[0] if existing else WorkOrderRule(
        contract_id=contract_id, site_id=site_id, class_group_id=class_group_id,
        frequency_id=frequency_id, valid_from=valid_from,
    )
    rule._pending_scope = nodes
    rule.client_wo, rule.contractor_wo, rule.valid_to = client_wo, contractor_wo, valid_to
    rule.billable, rule.billing_mode, rule.fixed_amount = billable, billing_mode, fixed_amount
    rule.full_clean()
    with transaction.atomic():
        rule.save()
        rule.scope_locations.set(nodes)
    rule._pending_scope = None
    return rule.pk


def list_rules(contract_id: int) -> list[dict]:
    """The contract's rules as plain dicts."""
    return [
        {
            "id": r.pk, "site_id": r.site_id, "class_group_id": r.class_group_id, "frequency_id": r.frequency_id,
            "scope_location_ids": sorted(n.pk for n in r.scope_locations.all()),
            "client_wo": r.client_wo, "contractor_wo": r.contractor_wo,
            "valid_from": r.valid_from, "valid_to": r.valid_to, "billable": r.billable,
            "billing_mode": r.billing_mode, "fixed_amount": r.fixed_amount,
        }
        for r in WorkOrderRule.objects.filter(contract_id=contract_id).prefetch_related("scope_locations")
    ]


def contracts_for_site(site_id: int) -> list[int]:
    """Ids of the contracts that have a work order rule at the site, distinct."""
    return list(WorkOrderRule.objects.filter(site_id=site_id).values_list("contract_id", flat=True).distinct())


def sites_for_contract(contract_id: int) -> list[int]:
    """Ids of the sites the contract's work order rules name, distinct, ordered by site code."""
    ids = WorkOrderRule.objects.filter(contract_id=contract_id).values_list("site_id", flat=True)
    return list(Site.objects.filter(pk__in=ids).order_by("code", "pk").values_list("pk", flat=True))


def _group_ids(asset_class_id: int) -> set[int]:
    group = AssetClass.objects.select_related("group").get(pk=asset_class_id).group
    return {group.pk} | {g.pk for g in group.ancestors()}


def _group_ids_many(asset_class_ids) -> dict[int, set[int]]:
    """{class id: its group's id and every ancestor's}; two queries whatever the number of classes."""
    parent = dict(ClassGroup.objects.values_list("pk", "parent_id"))
    wanted = set(asset_class_ids)
    group_of = dict(AssetClass.objects.filter(pk__in=wanted).values_list("pk", "group_id"))
    out = {}
    for cid in wanted:
        ids, g = set(), group_of[cid]  # an unknown class id raises KeyError (_group_ids raised DoesNotExist)
        while g and g not in ids:
            ids.add(g)
            g = parent.get(g)
        out[cid] = ids
    return out


def _valid_on(qs, on: date):
    return qs.filter(valid_from__lte=on).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on))


def rules_matching(
    site_id: int, asset_class_id: int, frequency_id: int, location_id: int, on: date, *, contract_id: int | None = None
) -> list[int]:
    """Ids of rules valid on `on` for this site and frequency whose group is the class's group or an
    ancestor of it, and whose scope covers the location (no links = the whole site). With `contract_id`
    only that contract's rules count; without it every contract's do (the Asset Register)."""
    return _matching(site_id, asset_class_id, frequency_id, Location.objects.get(pk=location_id), on, contract_id)


def rules_matching_levels(
    site_id: int, asset_class_id: int, frequency_id: int, levels: tuple[str, ...], on: date,
    *, contract_id: int | None = None,
) -> list[int]:
    """As rules_matching, for a location that may not exist yet (its four level texts, level 1 first)."""
    padded = tuple(levels) + ("",) * (4 - len(levels))
    where = Location(site_id=site_id, level1=padded[0], level2=padded[1], level3=padded[2], level4=padded[3])
    return _matching(site_id, asset_class_id, frequency_id, where, on, contract_id)


def _of_contract(qs, contract_id):
    return qs if contract_id is None else qs.filter(contract_id=contract_id)


def _matching(site_id, asset_class_id, frequency_id, location, on, contract_id=None) -> list[int]:
    rules = _valid_on(
        _of_contract(WorkOrderRule.objects.filter(
            site_id=site_id, frequency_id=frequency_id, class_group_id__in=_group_ids(asset_class_id)
        ), contract_id), on,
    ).prefetch_related("scope_locations").order_by("pk")
    return [
        r.pk for r in rules
        if not r.scope_locations.all() or any(covers(n, location) for n in r.scope_locations.all())
    ]


def move_impact(asset_ids, location_id: int) -> list[dict]:
    """Rules valid today whose coverage of these assets changes when they move to the location (core move impact).

    Returns [{"label", "count", "details"}]: one item for rules that stop covering some of the assets and one for
    rules that start covering some. A rule with no scope covers its whole site, so it never changes."""
    target = Location.objects.get(pk=location_id)
    moved = list(Asset.objects.filter(pk__in=asset_ids).select_related("location", "asset_class__group"))
    rules = list(_valid_on(WorkOrderRule.objects.filter(site_id=target.site_id), date.today())
                 .select_related("class_group", "frequency").prefetch_related("scope_locations"))
    groups = _group_ids_many({a.asset_class_id for a in moved})
    stop: dict[int, int] = {}
    start: dict[int, int] = {}
    for a in moved:
        ids = groups[a.asset_class_id]
        for r in rules:
            nodes = list(r.scope_locations.all())
            if not nodes or r.class_group_id not in ids:
                continue
            before = any(covers(n, a.location) for n in nodes)
            after = any(covers(n, target) for n in nodes)
            if before and not after:
                stop[r.pk] = stop.get(r.pk, 0) + 1
            elif after and not before:
                start[r.pk] = start.get(r.pk, 0) + 1
    by_id = {r.pk: r for r in rules}

    def lines(counts):
        return [f"{by_id[pk].describe()}: {n} asset(s)" for pk, n in sorted(counts.items())]

    return [
        {"label": "Work order rules that stop covering assets that move", "count": len(stop), "details": lines(stop)},
        {"label": "Work order rules that start covering assets that move", "count": len(start), "details": lines(start)},
    ]


class RuleMatcher:
    """A contract's rules at one site, loaded once, for matching many assets in memory.

    `matching` has the semantics of `rules_matching_levels` with `contract_id` (same rules, same order,
    pk ascending) but costs no query per call after the first use of a frequency / class."""

    def __init__(self, site_id: int, contract_id: int):
        self.site_id = site_id
        self._rules = list(WorkOrderRule.objects.filter(site_id=site_id, contract_id=contract_id)
                           .prefetch_related("scope_locations").order_by("pk"))
        self._nodes = {r.pk: list(r.scope_locations.all()) for r in self._rules}
        self._groups: dict[int, set[int]] = {}
        self._found: dict[tuple, list[int]] = {}

    def _group_ids(self, asset_class_id: int) -> set[int]:
        if not self._groups:  # the whole class tree, once (two queries), not a walk per class
            self._groups = _group_ids_many(AssetClass.objects.values_list("pk", flat=True))
        if asset_class_id not in self._groups:
            self._groups[asset_class_id] = _group_ids(asset_class_id)  # a class added since: raises as before if unknown
        return self._groups[asset_class_id]

    def matching(self, asset_class_id: int, frequency_id: int, levels: tuple[str, ...], on: date) -> list[int]:
        """Ids of the rules valid on `on` for the frequency whose group is the class's group or an ancestor
        and whose scope covers a location with these level texts (level 1 first; no links = whole site)."""
        padded = tuple(levels) + ("",) * (4 - len(levels))
        key = (asset_class_id, frequency_id, padded, on)
        if key not in self._found:
            where = Location(site_id=self.site_id, level1=padded[0], level2=padded[1], level3=padded[2],
                             level4=padded[3])
            groups = self._group_ids(asset_class_id)
            self._found[key] = [
                r.pk for r in self._rules
                if r.frequency_id == frequency_id and r.class_group_id in groups and r.valid_from <= on
                and (r.valid_to is None or r.valid_to >= on)
                and (not self._nodes[r.pk] or any(covers(n, where) for n in self._nodes[r.pk]))]
        return self._found[key]


def rule_matcher(site_id: int, contract_id: int) -> RuleMatcher:
    """Load the contract's rules at the site once; see RuleMatcher.matching."""
    return RuleMatcher(site_id, contract_id)


def covered_pairs(
    site_id: int, items: list[tuple[int, int]], frequency_ids: list[int], on: date, *, contract_id: int
) -> set[tuple[int, int]]:
    """Items are (asset_class_id, location_id). Returns the (asset_class_id, frequency_id) pairs for
    which at least one item has at least one matching rule of the contract valid on `on`."""
    locations = {l.pk: l for l in Location.objects.filter(pk__in={loc for _, loc in items})}
    rules = list(_valid_on(
        WorkOrderRule.objects.filter(site_id=site_id, contract_id=contract_id, frequency_id__in=frequency_ids), on
    ).prefetch_related("scope_locations"))
    groups = _group_ids_many({c for c, _ in items})
    out: set[tuple[int, int]] = set()
    for class_id, loc_id in items:
        for r in rules:
            if (class_id, r.frequency_id) in out or r.class_group_id not in groups[class_id]:
                continue
            nodes = list(r.scope_locations.all())
            if not nodes or any(covers(n, locations[loc_id]) for n in nodes):
                out.add((class_id, r.frequency_id))
    return out


def _valid_rules(site_id: int, frequency_ids, on: date, contract_id: int | None = None):
    return _valid_on(_of_contract(
        WorkOrderRule.objects.filter(site_id=site_id, frequency_id__in=list(frequency_ids)), contract_id), on)


def covered_subsystems(site_id: int, frequency_ids: list[int], on: date, *, contract_id: int) -> set[int]:
    """Ids of the top-level class groups (subsystems) under which a rule of the contract at the site, valid on `on` for
    one of the frequencies, has its class group. Scope is ignored."""
    groups = {g.pk: g.parent_id for g in ClassGroup.objects.all()}
    out: set[int] = set()
    for gid in _valid_rules(site_id, frequency_ids, on, contract_id).values_list("class_group_id", flat=True).distinct():
        seen = set()
        while groups.get(gid) is not None and gid not in seen:
            seen.add(gid)
            gid = groups[gid]
        out.add(gid)
    return out


def covered_group_frequencies(
    site_id: int, frequency_ids: list[int], on: date, *, contract_id: int
) -> set[tuple[int, int]]:
    """(class_group_id, frequency_id) of every rule of the contract at the site valid on `on` for one of the
    frequencies. Scope is ignored."""
    return set(_valid_rules(site_id, frequency_ids, on, contract_id).values_list("class_group_id", "frequency_id"))


def delete_site_rules(site_id: int) -> int:
    """Delete every work order rule of a site; returns the number removed."""
    RoundWorkOrder.objects.filter(rule__site_id=site_id).delete()
    count, _ = WorkOrderRule.objects.filter(site_id=site_id).delete()
    return count


def rule_info(rule_ids) -> dict[int, dict]:
    """Billing facts of each rule: client_wo, contractor_wo, billable, billing_mode, fixed_amount,
    class_group_id, frequency_id, site_id, contract_id."""
    return {
        r.pk: {
            "client_wo": r.client_wo, "contractor_wo": r.contractor_wo, "billable": r.billable,
            "billing_mode": r.billing_mode, "fixed_amount": r.fixed_amount, "class_group_id": r.class_group_id,
            "frequency_id": r.frequency_id, "site_id": r.site_id, "contract_id": r.contract_id,
        }
        for r in WorkOrderRule.objects.filter(pk__in=list(rule_ids))
    }


def fixed_rules_for_round(site_id: int, frequency_ids, on: date, *, contract_id: int) -> list[int]:
    """Ids of billable rules of the contract at the site in fixed_per_round mode, valid on `on`, for one of the frequencies.
    Scope is ignored."""
    return list(_valid_rules(site_id, frequency_ids, on, contract_id).filter(
        billable=True, billing_mode=WorkOrderRule.BillingMode.FIXED_PER_ROUND).order_by("pk").values_list("pk", flat=True))


def asset_work_orders(
    site_id: int, items: list[tuple[int, int, int]], frequency_ids, on: date, *, contract_id: int | None = None
) -> dict[int, list[dict]]:
    """For (asset_id, asset_class_id, location_id) items: the first matching rule of each frequency valid on
    `on`, as {asset_id: [{frequency_id, rule_id, client_wo}]} (each list ordered by frequency months). Assets
    no rule covers get an empty list. The reports use it for the work order columns and for "due"."""
    rules = list(_valid_rules(site_id, frequency_ids, on, contract_id).select_related("frequency").prefetch_related(
        "scope_locations").order_by("pk"))
    locations = {loc.pk: loc for loc in Location.objects.filter(pk__in={loc for _, _, loc in items})}
    groups = _group_ids_many({c for _, c, _ in items})
    out: dict[int, list[dict]] = {}
    for asset_id, class_id, loc_id in items:
        found: dict[int, tuple] = {}
        for r in rules:
            if r.frequency_id in found or r.class_group_id not in groups[class_id]:
                continue
            nodes = list(r.scope_locations.all())
            if not nodes or any(covers(n, locations[loc_id]) for n in nodes):
                found[r.frequency_id] = (r.frequency.months, r)
        out[asset_id] = [
            {"frequency_id": fid, "frequency_code": r.frequency.code, "rule_id": r.pk, "client_wo": r.client_wo}
            for fid, (_, r) in sorted(found.items(), key=lambda kv: kv[1][0])]
    return out


# -- work order numbers per round (stage 4a5-1 brief 2) -------------------------------------------
LOCKED_MESSAGE = "Work order numbers are fixed once a return is approved."

_LOCK_CHECKS: list = []


def register_numbers_lock(check) -> None:
    """Rounds' api installs `numbers_locked(round_id) -> bool` at startup (rules may not import rounds)."""
    if check not in _LOCK_CHECKS:
        _LOCK_CHECKS.append(check)


def create_round_numbers(round_id: int) -> int:
    """Create one RoundWorkOrder for each rule of the round's contract, site and frequencies valid on any day
    from planned start to planned end (blank end = start, blank start = today). Numbers come from the rule's row
    on the latest earlier round of the same site and contract, else from the rule itself. Returns the number
    created; rules that already have a row are left alone."""
    from sara.core.models import Round

    rnd = Round.objects.get(pk=round_id)
    start = rnd.planned_start or date.today()
    end = rnd.planned_end or start
    rules = WorkOrderRule.objects.filter(
        contract_id=rnd.contract_id, site_id=rnd.site_id, frequency__in=rnd.frequencies.all(),
        valid_from__lte=end).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=start))
    have = set(RoundWorkOrder.objects.filter(round_id=round_id).values_list("rule_id", flat=True))
    earlier = RoundWorkOrder.objects.filter(
        round__site_id=rnd.site_id, round__contract_id=rnd.contract_id, round_id__lt=round_id).order_by("round_id")
    previous = {row.rule_id: row for row in earlier}  # ascending round id: the latest earlier round wins
    made = 0
    for rule in rules.order_by("pk"):
        if rule.pk in have:
            continue
        src = previous.get(rule.pk) or rule
        RoundWorkOrder.objects.create(
            round_id=round_id, rule=rule, client_wo=src.client_wo, contractor_wo=src.contractor_wo)
        made += 1
    return made


def round_numbers(round_id: int) -> dict[int, dict]:
    """{rule_id: {"client_wo", "contractor_wo"}} of the round. A rule with no row (a round planned before 4a5-1)
    is absent: callers fall back to the rule's own numbers."""
    return {
        r.rule_id: {"client_wo": r.client_wo, "contractor_wo": r.contractor_wo}
        for r in RoundWorkOrder.objects.filter(round_id=round_id)}


def numbers_for(round_id: int, rule_ids) -> dict[int, dict]:
    """The numbers to use for `rule_ids` on a round: the round's own, else the rule's."""
    own = round_numbers(round_id)
    out = {}
    for rule_id, info in rule_info(rule_ids).items():
        out[rule_id] = own.get(rule_id) or {"client_wo": info["client_wo"], "contractor_wo": info["contractor_wo"]}
    return out


def round_number_rows(round_id: int) -> list[dict]:
    """The grid: one row per RoundWorkOrder, ordered subsystem, frequency months, rule id, as
    {rule_id, subsystem, frequency, scope, client_wo, contractor_wo}."""
    rows = RoundWorkOrder.objects.filter(round_id=round_id).select_related("rule__class_group", "rule__frequency")
    out = []
    for r in sorted(rows, key=lambda r: (r.rule.class_group.name, r.rule.frequency.months, r.rule_id)):
        scope = ", ".join(" / ".join(n.path()) for n in r.rule.scope_locations.all()) or "Whole site"
        out.append({"rule_id": r.rule_id, "subsystem": r.rule.class_group.name, "frequency": r.rule.frequency.code,
                    "scope": scope, "client_wo": r.client_wo, "contractor_wo": r.contractor_wo})
    return out


def set_round_numbers(round_id: int, numbers: dict, user=None) -> int:
    """Save {rule_id: {"client_wo"?, "contractor_wo"?}} on the round's rows; a missing key keeps the stored value.
    Each changed row is saved on its own so the audit log records every change. The lock after an approved return
    is refused here (the check rounds registers: numbers_locked; brief 7.11) with LOCKED_MESSAGE as a
    ValidationError, whoever the caller is. Returns the rows changed."""
    from sara.core.audit import acting_user

    if any(check(round_id) for check in _LOCK_CHECKS):
        raise ValidationError(LOCKED_MESSAGE)
    rows = {r.rule_id: r for r in RoundWorkOrder.objects.filter(round_id=round_id)}
    unknown = sorted(set(numbers) - set(rows))
    if unknown:
        raise ValidationError(f"The round has no work order numbers for rule {unknown[0]}.")
    changed = 0
    with transaction.atomic(), acting_user(user):
        for rule_id, new in numbers.items():
            row = rows[rule_id]
            client = str(new.get("client_wo", row.client_wo) or "").strip()
            contractor = str(new.get("contractor_wo", row.contractor_wo) or "").strip()
            if len(client) > 100 or len(contractor) > 100:
                raise ValidationError("A work order number is at most 100 characters.")
            if (client, contractor) != (row.client_wo, row.contractor_wo):
                row.client_wo, row.contractor_wo = client, contractor
                row.save()
                changed += 1
    return changed


def delete_round_numbers(site_id: int) -> int:
    """Delete the round work order numbers of a site's rounds (rounds' own delete uses it)."""
    count, _ = RoundWorkOrder.objects.filter(round__site_id=site_id).delete()
    return count


def rule_counts_for_groups(group_ids) -> dict[int, int]:
    """{class group id: number of work order rules set on that group}; groups with no rule are left out."""
    from django.db.models import Count

    rows = WorkOrderRule.objects.filter(class_group_id__in=list(group_ids)).values("class_group_id").annotate(n=Count("pk"))
    return {r["class_group_id"]: r["n"] for r in rows}
