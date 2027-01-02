"""Report builders (stage 4 brief 6). Each returns a report dict:

    {"title", "subtitle", "banner", "sections": [{"heading", "columns": [str], "rows": [[cell]], "bold": {row index}}]}

A cell is a str, int, Decimal, date or None; the page and the Excel export render the same dict, so they show the same
rows and columns. Reports read core models and other modules' api.py only."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Q

import sara.modules.billing.api as billing_api
import sara.modules.quotes.api as quotes_api
import sara.modules.returns.api as returns_api
import sara.modules.rounds.api as rounds_api
import sara.modules.work_order_rules.api as rules_api
from sara.core import asset_filters as asset_filters_mod
from sara.core.models import (
    Asset, ClassGroup, ClientClassCode, Contract, Defect, Field, Frequency, Location, Round, SeverityLevel, Site,
)

SERVICED = ("Pass", "Fail - defect raised")
NOT_TESTED = ("Not tested - no access", "Not tested - other")
ZERO = Decimal("0.00")


def _roots() -> dict[int, ClassGroup]:
    """{group id: its top-level group}."""
    groups = {g.pk: g for g in ClassGroup.objects.all()}
    out = {}
    for pk, g in groups.items():
        seen = {pk}
        while g.parent_id and g.parent_id in groups and g.parent_id not in seen:
            seen.add(g.parent_id)
            g = groups[g.parent_id]
        out[pk] = g
    return out


def _path(location) -> str:
    return " / ".join(location.path())


def _report(title, subtitle="", banner="", sections=None) -> dict:
    return {"title": title, "subtitle": subtitle, "banner": banner, "sections": sections or []}


def _section(heading, columns, rows, bold=()) -> dict:
    return {"heading": heading, "columns": columns, "rows": rows, "bold": set(bold)}


# -- Asset Register (6.3) -----------------------------------------------------------------------
def asset_register(site_id: int, *, levels=(), group_id=None, status="", customer=False, on: date | None = None,
                   asset_filters=None) -> dict:
    on = on or date.today()
    site = Site.objects.get(pk=site_id)
    qs = Asset.objects.filter(site_id=site_id).select_related("location", "asset_class__group")
    for i, value in enumerate(levels, start=1):
        if value:
            qs = qs.filter(**{f"location__level{i}": value})
    if group_id:
        qs = qs.filter(asset_class__group_id__in={group_id} | ClassGroup.objects.get(pk=group_id).descendant_ids())
    if status:
        qs = qs.filter(status=status)
    assets = sorted(asset_filters_mod.apply(qs, asset_filters or {}),
                    key=lambda a: (a.location.path(), a.asset_class.name, a.asset_ref))

    roots = _roots()
    fields = list(Field.objects.filter(active=True).order_by("order", "key"))
    if customer:
        fields = [f for f in fields if f.audience == Field.Audience.CUSTOMER]
    client_id_field = next((f for f in fields if f.role == "client_asset_id"), None)
    other_fields = [f for f in fields if f.role != "client_asset_id"]

    codes = list(ClientClassCode.objects.filter(client_id=site.client_id))
    by_class = {c.asset_class_id: c.code for c in codes if c.asset_class_id}
    by_group = {c.class_group_id: c.code for c in codes if c.class_group_id}

    frequencies = list(Frequency.objects.values_list("pk", flat=True))
    wos = rules_api.asset_work_orders(
        site_id, [(a.pk, a.asset_class_id, a.location_id) for a in assets], frequencies, on)
    served = returns_api.last_serviced([a.pk for a in assets])

    columns = ["Asset ref", "Location", "Subsystem", "Class", "Status", "Last serviced"]
    if client_id_field:
        columns.append("Client asset ID")
    columns += ["Client group code", "Client class code", "Work orders"] + [f.label for f in other_fields]
    rows = []
    for a in assets:
        root = roots[a.asset_class.group_id]
        row = [a.asset_ref, _path(a.location), root.name, a.asset_class.name, a.get_status_display(),
               served.get(a.pk)]
        if client_id_field:
            row.append(a.values.get(client_id_field.key, ""))
        row += [by_group.get(root.pk, ""), by_class.get(a.asset_class_id, ""),
                "; ".join(f"{w['frequency_code']}: {w['client_wo']}" for w in wos[a.pk])]
        row += [_value(a.values.get(f.key)) for f in other_fields]
        rows.append(row)
    return _report("Asset Register", f"{site.code} {site.name}", sections=[_section("", columns, rows)])


def _value(value):
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return value if isinstance(value, (int, Decimal, date)) else str(value)


# -- Assurance Report (6.4) -----------------------------------------------------------------------
def assurance(round_id: int, *, group_by="") -> dict:
    rnd = Round.objects.select_related("site", "contract").get(pk=round_id)
    info = rounds_api.round_assets(round_id)
    assets = {a["asset_id"]: a for a in info["assets"]}
    covered = rules_api.asset_work_orders(
        info["site_id"], [(a["asset_id"], a["class_id"], a["location_id"]) for a in info["assets"]],
        info["frequency_ids"], info["on"], contract_id=info["contract_id"])
    due = {pk for pk, found in covered.items() if found}
    refs = dict(Asset.objects.filter(pk__in=due).values_list("pk", "asset_ref"))
    roots = _roots()
    group_of = dict(Asset.objects.filter(pk__in=due).values_list("pk", "asset_class__group_id"))
    sub_of = {pk: roots[g].name for pk, g in group_of.items()}
    results = {r["asset_id"]: r for r in returns_api.round_results(round_id) if r["asset_id"] in due}

    def key_of(result) -> list[str]:
        if group_by == "date":
            return [result["date_serviced"].isoformat() if result["date_serviced"] else "(no date)"]
        initials = [x.strip() for x in (result["tech_initials"] or "").split("/") if x.strip()]
        return initials or ["(none)"]

    per = defaultdict(lambda: {"due": 0, "served": 0, "nta": 0, "nto": 0, "missing": 0})
    groups = defaultdict(lambda: defaultdict(lambda: {"served": 0, "nta": 0, "nto": 0}))
    missing = []
    # A subsystem with assets on the copies but nothing due still gets its row (due 0, coverage "-").
    for g in Asset.objects.filter(pk__in=list(assets)).values_list("asset_class__group_id", flat=True).distinct():
        per[roots[g].name]  # noqa: B018 - creates the default entry
    for pk in sorted(due, key=lambda p: refs[p]):
        sub = sub_of[pk]
        per[sub]["due"] += 1
        res = results.get(pk)
        if res is None:
            per[sub]["missing"] += 1
            missing.append(pk)
            continue
        slot = "served" if res["result"] in SERVICED else "nta" if res["result"] == NOT_TESTED[0] else (
            "nto" if res["result"] == NOT_TESTED[1] else None)
        if slot is None:
            continue
        per[sub][slot] += 1
        if group_by in ("date", "technician"):
            for key in key_of(res):
                groups[sub][key][slot] += 1

    columns = ["Site", "Subsystem"] + (["Group"] if group_by else []) + [
        "Due", "Serviced", "Not tested - no access", "Not tested - other", "Not reported", "Coverage %"]
    rows, bold = [], set()
    for sub in sorted(per):
        p = per[sub]
        coverage = f"{p['served'] / p['due'] * 100:.1f}%" if p["due"] else "-"
        bold.add(len(rows))
        rows.append([rnd.site.code, sub] + (["Total"] if group_by else []) + [
            p["due"], p["served"], p["nta"], p["nto"], p["missing"], coverage])
        for key in sorted(groups.get(sub, {})):
            g = groups[sub][key]
            rows.append(["", sub, key, "", g["served"], g["nta"], g["nto"], "", ""])
    sections = [_section("", columns, rows, bold)]
    if missing:
        listed = [[refs[pk], _path_of(assets[pk]["location_id"]), sub_of[pk]] for pk in missing]
        sections.append(_section("Not reported", ["Asset ref", "Location", "Subsystem"], listed))
    return _report("Assurance Report", f"{rnd.site.code} {rnd.contract.name} {rnd.period_label}", sections=sections)


def _path_of(location_id: int) -> str:
    return _path(Location.objects.get(pk=location_id))


# -- Defect Report (6.5) --------------------------------------------------------------------------
PRIORITY_CHOICES = [("1", "1 only"), ("2", "1 to 2"), ("3", "1 to 3"), ("4", "1 to 4")]


DEFAULT_STATUS = "open,quoted,approved"  # the Defect Report's default: a quoted or approved defect is still to do


def _status_names(status) -> list:
    return [s for s in str(status or "").split(",") if s]


def _defect_items(site_id, *, contract_id=None, group_id=None, building="", status=DEFAULT_STATUS,
                  max_rank=None) -> list:
    """The Defect Report's defects in its order (priority rank, location path, asset ref, id)."""
    qs = Defect.objects.filter(Q(asset__site_id=site_id) | Q(asset__isnull=True, location__site_id=site_id)).select_related(
        "asset__location", "asset__asset_class", "location", "severity", "round__site", "round__contract")
    if contract_id:
        qs = qs.filter(round__contract_id=contract_id)
    if group_id:
        qs = qs.filter(asset__asset_class__group_id__in={group_id} | ClassGroup.objects.get(pk=group_id).descendant_ids())
    if building:
        qs = qs.filter(Q(asset__location__level1=building) | Q(asset__isnull=True, location__level1=building))
    if status:
        qs = qs.filter(status__in=_status_names(status))
    if max_rank:
        qs = qs.filter(severity__rank__lte=max_rank)

    return sorted(qs, key=lambda d: (d.severity.rank, _where(d).path(), d.asset.asset_ref if d.asset_id else "", d.pk))


def _where(d):
    return d.asset.location if d.asset_id else d.location


def defect_ids(site_id: int, **filters) -> list[int]:
    """Ids of the defects the Defect Report would list, in its order (same filters and defaults as `defects`)."""
    return [d.pk for d in _defect_items(site_id, **filters)]


def defects(
    site_id: int, *, contract_id=None, group_id=None, building="", status=DEFAULT_STATUS, max_rank=None, customer=False,
) -> dict:
    """Open, quoted and approved defects (by default) at a site over every contract of its client, narrowed by the optional filters (6.1 to 6.4)."""
    site = Site.objects.get(pk=site_id)
    items = _defect_items(site_id, contract_id=contract_id, group_id=group_id, building=building, status=status,
                          max_rank=max_rank)
    where = _where
    columns = ["Priority", "Severity", "Contract", "Description", "Asset", "Location", "Status", "Needs inspection",
               "Round", "Raised", "Quote", "Quote status"]
    quoted = quotes_api.defect_quotes([d.pk for d in items])
    if not customer:
        columns += ["Material required", "Labour required", "Plant required"]
    rows = []
    for d in items:
        row = [d.severity.rank, d.severity.name, d.round.contract.name if d.round_id else "-", d.description,
               d.asset.asset_ref if d.asset_id else "", _path(where(d)), d.get_status_display(),
               "Yes" if d.needs_inspection else "No", f"{d.round}" if d.round_id else "", d.created_at.date(),
               *quoted.get(d.pk, ("", ""))]
        if not customer:
            row += [d.material_required, d.labour_required, d.plant_required]
        rows.append(row)
    contract = Contract.objects.get(pk=contract_id).name if contract_id else "All"
    priority = dict(PRIORITY_CHOICES).get(str(max_rank), "All") if max_rank else "All"
    heading = " | ".join([
        f"Contract: {contract}", f"Priority: {priority}",
        f"Class group: {ClassGroup.objects.get(pk=group_id).path() if group_id else 'All'}",
        f"Building: {building or 'All'}", f"Status: {', '.join(dict(Defect.Status.choices).get(s, s) for s in _status_names(status)) or 'All'}"])
    return _report("Defect Report", f"{site.code} {site.name}", sections=[_section(heading, columns, rows)])


def contracts_at_site(site_id: int) -> list[tuple[str, str]]:
    """Contracts with a rule or a round at the site, by name."""
    ids = set(rules_api.contracts_for_site(site_id)) | set(
        Round.objects.filter(site_id=site_id).values_list("contract_id", flat=True))
    return [(str(c.pk), c.name) for c in Contract.objects.filter(pk__in=ids).order_by("name")]


# -- Billing Report (6.6) -------------------------------------------------------------------------

def billing(round_id: int) -> dict:
    rnd = Round.objects.select_related("site", "contract").get(pk=round_id)
    lines = billing_api.lines_for_round(round_id)
    totals = billing_api.round_totals(round_id)
    results = returns_api.round_results(round_id)
    banner = ""
    if rnd.status not in (Round.Status.APPROVED, Round.Status.CLOSED):
        banner = f"Round not yet approved: {rounds_api.round_assets(round_id)['copies_open']} copies not imported"
    exported = sorted(x["exported_at"] for x in lines if x["exported_at"])
    subtitle = f"{rnd.site.code} {rnd.contract.name} {rnd.period_label}"
    if exported:
        subtitle += f" - Exported {exported[0].date().isoformat()}"

    sections = []
    groups: dict[tuple, list[dict]] = {}
    for line in lines:
        groups.setdefault((line["client_wo"], line["contractor_wo"], line["frequency_code"], line["kind"],
                           line["rule_id"] if line["kind"] == "lump_sum" else None), []).append(line)
    columns = ["Asset ref", "Class", "SOR code", "Variant", "Unit price", "Total"]
    for (client, contractor, freq, kind, rule_id), members in groups.items():
        heading = f"Client WO {client or '-'} | Contractor WO {contractor or '-'} | {freq}"
        if kind == "lump_sum":
            heading += " | lump sum"
            rows = [["Lump sum", "", "", "", x["unit_price"], x["total"]] for x in members]
            for r in results:
                if any(w["rule_id"] == rule_id for w in r["work_orders"]):
                    rows.append([r["asset_ref"], r["class_name"], "", r["rate_variant"], ZERO, ZERO])
        else:
            rows = [[x["asset_ref"], x["class_name"], x["sor_code"], x["rate_variant"], x["unit_price"], x["total"]]
                    for x in members]
        rows.append(["Work order subtotal", "", "", "", "", sum((x["total"] for x in members), ZERO)])
        sections.append(_section(heading, columns, rows, bold={len(rows) - 1}))
    label = {"exclusive": "GST (added)", "inclusive": "GST (included)"}.get(totals["gst_setting"], "GST (none)")
    sections.append(_section("Totals", ["", "Amount"], [
        ["Subtotal", totals["subtotal"]], [label, totals["gst"]], ["Total", totals["total"]]], bold={2}))
    sections.append(_section("Exceptions", ["Asset ref", "Frequency", "Reason"], _billing_exceptions(rnd, lines, results)))
    return _report("Billing Report", subtitle, banner, sections)


def _billing_exceptions(rnd, lines, results) -> list[list]:
    rows = []
    for u in billing_api.unpriced_links(rnd.pk):
        rows.append([u["asset_ref"], u["frequency_code"], u["reason"]])
    ids = {w["rule_id"] for r in results for w in r["work_orders"]}
    info = rules_api.rule_info(ids)
    for r in results:
        for w in r["work_orders"]:
            if not info[w["rule_id"]]["billable"]:
                rows.append([r["asset_ref"], w["frequency_code"], "Work order rule is not billable"])
    for e in returns_api.accepted_exceptions(rnd.pk, ["no_work_order"]):
        rows.append([e["asset_ref"], "", f"Accepted with no work order: {e['reason']}"])
    billed = {x["rule_id"] for x in lines if x["kind"] == "lump_sum"}
    on = rounds_api.round_assets(rnd.pk)
    code = dict(Frequency.objects.values_list("pk", "code"))
    for rule_id in rules_api.fixed_rules_for_round(
            rnd.site_id, on["frequency_ids"], on["on"], contract_id=rnd.contract_id):
        if rule_id not in billed:
            rows.append(["", code[rules_api.rule_info([rule_id])[rule_id]["frequency_id"]],
                         "Lump sum not billed: no results"])
    return rows


# -- Service summary (4a5-1 brief 4) --------------------------------------------------------------
SUMMARY_COLUMNS = ["Site", "Client WO", "Subsystem", "Class", "Frequency", "Serviced", "Passed", "Failed", "Not tested"]


def service_summary(client_id: int, *, contract_id=None, site_ids=None, date_from: date | None = None,
                    date_to: date | None = None) -> dict:
    """Serviced, passed, failed and not tested per site, client WO, subsystem, class and frequency, with a total row
    per site and a grand total. The counts are returns.api.service_counts."""
    from sara.core.models import Client

    client = Client.objects.get(pk=client_id)
    counts = returns_api.service_counts(client_id, contract_id, site_ids, date_from, date_to)
    rows, bold = [], set()
    grand = [0, 0, 0, 0]

    def total_row(label, tot):
        bold.add(len(rows))
        rows.append([label, "", "", "", "", *tot])

    site_total = [0, 0, 0, 0]
    current = None
    for c in counts:
        if current is not None and c["site_id"] != current:
            total_row(f"{site_code} total", site_total)
            site_total = [0, 0, 0, 0]
        current, site_code = c["site_id"], c["site_code"]
        nums = [c["serviced"], c["passed"], c["failed"], c["not_tested"]]
        rows.append([c["site_code"], c["client_wo"], c["subsystem"], c["class_name"], c["frequency_code"], *nums])
        for i, n in enumerate(nums):
            site_total[i] += n
            grand[i] += n
    if current is not None:
        total_row(f"{site_code} total", site_total)
        total_row("Total", grand)
    parts = [f"Contract: {Contract.objects.get(pk=contract_id).name if contract_id else 'All'}",
             f"Sites: {', '.join(Site.objects.filter(pk__in=site_ids).order_by('code').values_list('code', flat=True)) if site_ids else 'All'}",
             f"From: {date_from.isoformat() if date_from else '-'}", f"To: {date_to.isoformat() if date_to else '-'}"]
    return _report("Service summary", client.name, sections=[_section(" | ".join(parts), SUMMARY_COLUMNS, rows, bold)])


# -- filters --------------------------------------------------------------------------------------
def clients() -> list[tuple[str, str]]:
    from sara.core.models import Client

    return [(str(c.pk), f"{c.code} {c.name}") for c in Client.objects.order_by("code")]


def contracts_of_client(client_id: int) -> list[tuple[str, str]]:
    return [(str(c.pk), c.name) for c in Contract.objects.filter(client_id=client_id).order_by("name")]


def sites_of_client(client_id: int) -> list[tuple[str, str]]:
    return [(str(s.pk), f"{s.code} {s.name}") for s in Site.objects.filter(client_id=client_id).order_by("code")]


def sites() -> list[tuple[str, str]]:
    return [(str(s.pk), f"{s.client.code} / {s.code} {s.name}")
            for s in Site.objects.select_related("client").order_by("client__code", "code")]


def rounds() -> list[tuple[str, str]]:
    return [(str(r.pk), str(r)) for r in Round.objects.select_related("site", "contract").order_by(
        "site__code", "contract__number", "period_label")]
