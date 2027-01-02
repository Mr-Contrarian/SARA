"""The data side of a fill (stage 4a3 brief 2 and 10): scope -> rows of source values, header values, name parts.

Rows are dicts {source key: value}; values are what SARA holds (str, int, Decimal, date) and "" when it holds
nothing. `_loc` (site name, level names) feeds the location_path column; `_wos` lists the row's client work orders
for the header sources. Other modules are read through their api (core models directly, as the reports do).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import sara.modules.billing.api as billing_api
import sara.modules.reports.api as reports_api
import sara.modules.returns.api as returns_api
import sara.modules.rounds.api as rounds_api
import sara.modules.work_order_rules.api as rules_api
from sara.core import asset_filters as asset_filters_mod
from sara.core import registry
from sara.core.models import (
    Asset, ClassGroup, Client, ClientClassCode, Contract, Defect, Field, Frequency, Location, Round, Site,
)

from . import kinds
from .errors import FillRefused

SERVICED = ("Pass", "Fail - defect raised")
VARIOUS = "Various"
HEADER_NO_VARIOUS = {"client_name", "report_date", "row_count", "date_serviced"}


class ScopeError(FillRefused):
    """The scope does not fit the template's kind (the message is shown to the user)."""


@dataclass
class Data:
    rows: list[dict]
    header: dict[str, object]
    name_parts: tuple[str, str]  # (site code or client code, period or date)
    client_id: int = 0
    notes: list[str] = field(default_factory=list)
    left_out: int = 0  # rows dropped by the template's row filter (4a5-1b brief 2.4)
    missing: list = field(default_factory=list)  # assets lacking a detail their class code requires (4a5-2 brief 1.4)


BLANK = "(blank)"


def leave_out_rows(rows: list[dict], leave_out) -> tuple[list[dict], int]:
    """(kept rows, number dropped). `leave_out` is (source key, values) or None. A row goes when its cell,
    trimmed and lower-cased, equals a value trimmed and lower-cased; `(blank)` matches an empty cell (brief 2.3).
    One in-memory pass; no queries."""
    if not leave_out or not leave_out[0]:
        return rows, 0
    key, values = leave_out
    wanted = {str(v).strip().lower() for v in values or [] if str(v).strip()}
    if BLANK in wanted:
        wanted.add("")
    if not wanted:
        return rows, 0
    # a list-valued cell matches when any item does (an empty list is blank)
    kept = [r for r in rows if not ({t.strip().lower() for t in cell_texts(r.get(key, ""))} & wanted)]
    return kept, len(rows) - len(kept)


def cell_texts(value) -> list[str]:
    """Every text a source value holds: a list gives one per item (one blank when empty), any other value one."""
    if isinstance(value, (list, tuple)):
        return [text_of(v) for v in value] or [""]
    return [text_of(value)]


def text_of(value) -> str:
    """The text of a source value, as the value map and the text output type see it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value == value.to_integral() else format(value, "f")
    return str(value)


def yes_no(flag) -> str:
    return "Yes" if flag else "No"


def _roots() -> dict[int, ClassGroup]:
    groups = {g.pk: g for g in ClassGroup.objects.all()}
    out = {}
    for pk, g in groups.items():
        seen = {pk}
        while g.parent_id and g.parent_id in groups and g.parent_id not in seen:
            seen.add(g.parent_id)
            g = groups[g.parent_id]
        out[pk] = g
    return out


# (word shown, asset field role) of the details a client's class code can require (brief 1.4)
REQUIRED_ROLES = [("barcode", "barcode"), ("make", "manufacturer"), ("model", "model"), ("serial", "serial")]


def _required_of(code) -> set:
    flags = {"barcode": code.barcode_required, "make": code.make_required, "model": code.model_required,
             "serial": code.serial_required}
    return {word for word, on in flags.items() if on}


def missing_list(rows: list[dict]) -> list[dict]:
    """The kept asset rows that lack a required detail: asset ref, site ref, class, what is missing."""
    return [{"asset_ref": r["asset_ref"], "site_ref": r.get("_site_ref", ""), "class": r["class"],
             "missing": ", ".join(r["_missing"])} for r in rows if r.get("_missing")]


class AssetValues:
    """Asset-source values for assets of one client, with the lookups done once."""

    def __init__(self, client_id: int):
        self.client = Client.objects.get(pk=client_id)
        self.fields = list(Field.objects.filter(active=True).order_by("order", "key"))
        self.role_key: dict[str, str] = {}
        for f in self.fields:
            if f.role and f.role not in self.role_key:
                self.role_key[f.role] = f.key
        self.roots = _roots()
        codes = list(ClientClassCode.objects.filter(client_id=client_id))
        self.by_class = {c.asset_class_id: c.code for c in codes if c.asset_class_id}
        self.by_group = {c.class_group_id: c.code for c in codes if c.class_group_id}
        self.required_class = {c.asset_class_id: _required_of(c) for c in codes if c.asset_class_id}
        self.required_group = {c.class_group_id: _required_of(c) for c in codes if c.class_group_id}
        self.frequency_codes = list(Frequency.objects.order_by("months").values_list("code", flat=True))

    def role(self, asset, role) -> str:
        key = self.role_key.get(role)
        return text_of((asset.values or {}).get(key)) if key else ""

    def missing_details(self, asset, root) -> list[str]:
        """Details the asset's class code requires and the asset lacks: the class's own code row, else the
        subsystem's (brief 1.4)."""
        required = self.required_class.get(asset.asset_class_id) or self.required_group.get(root.pk) or ()
        return [word for word, role in REQUIRED_ROLES if word in required and not self.role(asset, role).strip()]

    def values(self, asset, wos: list[dict], last_serviced=None) -> dict:
        loc, site = asset.location, asset.site
        root = self.roots[asset.asset_class.group_id]
        row = {
            "asset_ref": asset.asset_ref, "barcode": self.role(asset, "barcode"),
            "client_asset_id": self.role(asset, "client_asset_id"), "class": asset.asset_class.name,
            "class_group": asset.asset_class.group.name, "subsystem": root.name,
            "client_class_code": self.by_class.get(asset.asset_class_id, ""),
            "client_group_code": self.by_group.get(root.pk, ""),
            "manufacturer": self.role(asset, "manufacturer"), "status": asset.status,
            "site_code": site.code, "site_name": site.name,
            "level1": loc.level1, "level2": loc.level2, "level3": loc.level3, "level4": loc.level4,
            "client_name": self.client.name,
            "work_orders": [w["client_wo"] for w in wos],  # plain numbers; the column joins them (4a7 brief 1.1)
            "last_serviced": last_serviced or "",
            "_loc": (site.name, (loc.level1, loc.level2, loc.level3, loc.level4)),
            "_wos": [w["client_wo"] for w in wos if w["client_wo"]],
            "_missing": self.missing_details(asset, root),
            "_site_ref": self.role(asset, "site_ref"),
        }
        for f in self.fields:
            row[f"field:{f.key}"] = text_of((asset.values or {}).get(f.key))
        for code in self.frequency_codes:
            row[f"work_order:{code}"] = next((w["client_wo"] for w in wos if w["frequency_code"] == code), "")
        return row


def blank_asset_row(av: AssetValues, loc: Location | None = None) -> dict:
    """A defect with no asset: every asset source blank; location_path falls back to the defect's own location."""
    row = {k: "" for k, _ in _asset_keys()}
    for f in av.fields:
        row[f"field:{f.key}"] = ""
    for code in av.frequency_codes:
        row[f"work_order:{code}"] = ""
    row["_loc"] = (loc.site.name, (loc.level1, loc.level2, loc.level3, loc.level4)) if loc else ("", ("",) * 4)
    row["_wos"] = []
    row["work_orders"] = []
    return row


def _asset_keys():
    from . import sources

    return sources.ASSET + sources.REGISTER_ONLY


DEFAULT_PATH_JOIN = " / "  # used when the column or part has no Join with of its own (4a7 brief 2.5)


def location_path(row: dict, include_site=True, site_sep=None, level_sep=None, level_seps=(None, None, None)) -> str:
    """Site, then the levels. `level_sep` is the column's Join with (None or blank = ` / `); `site_sep` defaults to
    it; `level_seps` is the text before level 2, 3 and 4 (None = `level_sep`, "" = none).
    Empty levels and levels equal to the import gap text `-` are skipped with the separator before them (6.3)."""
    site_name, levels = row.get("_loc", ("", ()))
    level_sep = level_sep or DEFAULT_PATH_JOIN
    site_sep = level_sep if site_sep is None else site_sep
    seps = (None, *level_seps)
    path = ""
    for i, level in enumerate(levels):
        if not level or level.strip() == "-":
            continue
        if path:
            sep = seps[i] if i < len(seps) else None
            path += (level_sep if sep is None else sep)
        path += level
    if include_site and site_name:
        return f"{site_name}{site_sep}{path}" if path else site_name
    return path


def _sorted_assets(assets):
    """The Asset Register report's order (reports/data.py): location path, class name, asset ref."""
    return sorted(assets, key=lambda a: (a.location.path(), a.asset_class.name, a.asset_ref))


def _wo_items(assets):
    return [(a.pk, a.asset_class_id, a.location_id) for a in assets]


# -- round handover -------------------------------------------------------------------------------
def round_handover(round_id: int, leave_out=None) -> Data:
    rnd = Round.objects.select_related("site", "contract__client").filter(pk=round_id).first()
    if rnd is None:
        raise ScopeError("That round does not exist.")
    if rnd.status not in (Round.Status.APPROVED, Round.Status.CLOSED):
        raise ScopeError(f"Round {rnd.period_label} is not approved yet.")
    details = returns_api.round_result_details(round_id)
    assets = {a.pk: a for a in Asset.objects.filter(pk__in=[d["asset_id"] for d in details]).select_related(
        "location", "site", "asset_class__group")}
    info = rounds_api.round_assets(round_id)
    items = [(a.pk, a.asset_class_id, a.location_id) for a in assets.values()]
    wos = rules_api.asset_work_orders(
        rnd.site_id, items, info["frequency_ids"], info["on"], contract_id=rnd.contract_id)
    own = rules_api.round_numbers(round_id)  # the round's numbers over the rule's (4a5-1 brief 7.9)
    wos = {k: [{**w, **{"client_wo": own[w["rule_id"]]["client_wo"]}} if w["rule_id"] in own else w for w in v]
           for k, v in wos.items()}
    served = returns_api.last_serviced(list(assets))
    av = AssetValues(rnd.site.client_id)
    defect_assets = set(Defect.objects.filter(round_id=round_id, asset__isnull=False).values_list("asset_id", flat=True))
    rows = []
    for d in sorted(details, key=lambda d: (assets[d["asset_id"]].location.path(), d["asset_ref"])):
        a = assets[d["asset_id"]]
        row = av.values(a, wos.get(a.pk, []), served.get(a.pk))
        row.update({
            "result": d["result"],
            "serviced_yes_no": yes_no(d["result"] in SERVICED),
            "defect_yes_no": yes_no(a.pk in defect_assets),
            "date_serviced": d["date_serviced"] or "",
            "technician_names": list(d["technician_names"]),
            "technician_initials": d["tech_initials"],
            "tech_notes": d["tech_notes"],
            "round_period": rnd.period_label,
            "frequencies": list(d["frequency_codes"]),
            "contract_number": rnd.contract.number, "contract_name": rnd.contract.name,
            "is_new": yes_no(d["result"] == "New asset"),
        })
        rows.append(row)
    rows, dropped = leave_out_rows(rows, leave_out)
    return Data(rows, _header(rows, rnd.site, rnd.contract, rnd.period_label, rnd.contract.client),
                (rnd.site.code, rnd.period_label), rnd.site.client_id, left_out=dropped, missing=missing_list(rows))


# -- asset register -------------------------------------------------------------------------------
def asset_register(site_id: int, contract_id=None, leave_out=None, asset_filters=None, *, levels=(), group_id=None,
                   status="") -> Data:
    """The register's rows. `levels` (one value per location level, blank = any), `group_id` (class group and below)
    and `status` narrow the assets as the report page's own filters do (4a8 A5)."""
    site = Site.objects.select_related("client").filter(pk=site_id).first()
    if site is None:
        raise ScopeError("That site does not exist.")
    contract = Contract.objects.filter(pk=contract_id).first() if contract_id else None
    qs = Asset.objects.filter(site_id=site_id).select_related("location", "site", "asset_class__group")
    for i, value in enumerate(levels, start=1):
        if value:
            qs = qs.filter(**{f"location__level{i}": value})
    group = ClassGroup.objects.filter(pk=group_id).first() if group_id else None
    if group is not None:
        qs = qs.filter(asset_class__group_id__in={group.pk} | group.descendant_ids())
    if status:
        qs = qs.filter(status=status)
    assets = asset_filters_mod.apply(_sorted_assets(qs), asset_filters or {})
    frequencies = list(Frequency.objects.values_list("pk", flat=True))
    wos = rules_api.asset_work_orders(
        site_id, _wo_items(assets), frequencies, date.today(), contract_id=contract_id)
    served = returns_api.last_serviced([a.pk for a in assets])
    av = AssetValues(site.client_id)
    rows = [av.values(a, wos.get(a.pk, []), served.get(a.pk)) for a in assets]
    rows, dropped = leave_out_rows(rows, leave_out)
    return Data(rows, _header(rows, site, contract, "", site.client, use_last=True), (site.code, date.today().isoformat()),
                site.client_id, left_out=dropped, missing=missing_list(rows))


# -- defects --------------------------------------------------------------------------------------
def defects(scope: dict, leave_out=None) -> Data:
    filters = {k: scope.get(k) for k in ("contract_id", "group_id", "building", "status", "max_rank") if k in scope}
    filters.setdefault("status", kinds.DEFAULT_DEFECT_STATUS)
    filters["building"] = filters.get("building") or ""
    site = Site.objects.select_related("client").filter(pk=scope.get("site_id")).first()
    if site is None:
        raise ScopeError("That site does not exist.")
    ids = reports_api.defect_ids(site.pk, **filters)
    return _defect_data(site, ids, filters, leave_out)


def quote_defects(scope: dict, leave_out=None) -> Data:
    """The defects of one quote with the quote's costs (spec 10: the quote comes from the registered data source)."""
    source = registry.data_source(kinds.QUOTE)
    if source is None:
        raise ScopeError("Quotes are not installed.")
    try:
        found = source["build"](scope.get("quote_id"), bool(scope.get("preview")))
    except ValueError as exc:
        raise ScopeError(str(exc)) from exc
    site = Site.objects.select_related("client").filter(pk=found["site_id"]).first()
    if site is None:
        raise ScopeError("That quote has no site.")
    ids = [d["defect_id"] for d in found["defects"]]
    extra = {d["defect_id"]: d for d in found["defects"]}
    data = _defect_data(site, ids, {"contract_id": found["contract_id"]}, leave_out, extra=extra)
    data.header.update(found["header"])
    data.name_parts = (found["header"]["quote_number"], "DRAFT" if found["draft"] else site.code)
    for i, row in enumerate(data.rows, start=1):
        for note in row.get("_quote_notes", []):
            data.notes.append(f"Row {i} ({row.get('asset_ref') or 'defect ' + str(row['defect_id'])}): {note}")
    return data


def _defect_data(site, ids, filters, leave_out, extra=None) -> Data:
    found = {d.pk: d for d in Defect.objects.filter(pk__in=ids).select_related(
        "asset__location", "asset__site", "asset__asset_class__group", "location__site", "severity",
        "round__contract")}
    av = AssetValues(site.client_id)
    assets = [d.asset for d in found.values() if d.asset_id]
    frequencies = list(Frequency.objects.values_list("pk", flat=True))
    wos = rules_api.asset_work_orders(site.pk, _wo_items(assets), frequencies, date.today())
    served = returns_api.last_serviced([a.pk for a in assets])
    source = registry.data_source(kinds.QUOTE)  # defects on a live quote (4a8 A4); quotes is never imported
    quoted = source["defect_quotes"](list(found)) if source and source.get("defect_quotes") else {}
    round_wos: dict[int, dict[str, list[str]]] = {}
    rows = []
    for pk in ids:
        d = found[pk]
        if d.asset_id:
            row = av.values(d.asset, wos.get(d.asset_id, []), served.get(d.asset_id))
        else:
            row = blank_asset_row(av, d.location)
        rnd = d.round
        if rnd is not None and d.asset_id:
            if rnd.pk not in round_wos:
                by_ref: dict[str, list[str]] = {}
                for w in returns_api.result_work_orders(rnd.pk):
                    if w["client_wo"] and w["client_wo"] not in by_ref.setdefault(w["asset_ref"], []):
                        by_ref[w["asset_ref"]].append(w["client_wo"])
                round_wos[rnd.pk] = by_ref
            wo_list = round_wos[rnd.pk].get(d.asset.asset_ref, [])
        else:
            wo_list = []
        row.update({k: v for k, v in (extra or {}).get(pk, {}).items() if k != "_notes"})
        row["_quote_notes"] = (extra or {}).get(pk, {}).get("_notes", [])
        row.update({
            "defect_id": d.pk, "description": d.description, "severity_label": d.severity.name, "defect_category": d.category,
            "severity_rank": d.severity.rank, "defect_status": d.status,
            "needs_inspection": yes_no(d.needs_inspection), "labour_required": d.labour_required,
            "material_required": d.material_required, "plant_required": d.plant_required,
            "raised_date": d.created_at.date(), "round_period": rnd.period_label if rnd else "",
            "round_work_orders": list(wo_list),
            "defect_quote": quoted.get(pk, ("", ""))[0], "defect_quote_status": quoted.get(pk, ("", ""))[1],
            "contract_number": rnd.contract.number if rnd else "", "contract_name": rnd.contract.name if rnd else "",
        })
        row["_wos"] = wo_list
        rows.append(row)
    rows, dropped = leave_out_rows(rows, leave_out)
    contract = Contract.objects.filter(pk=filters.get("contract_id")).first() if filters.get("contract_id") else None
    header = _header(rows, site, None, "", site.client)
    if contract is not None and not any(r["contract_number"] for r in rows):
        header["contract_number"], header["contract_name"] = contract.number, contract.name
    return Data(rows, header, (site.code, date.today().isoformat()), site.client_id, left_out=dropped)


# -- billing --------------------------------------------------------------------------------------
def billing(round_id: int) -> Data:
    rnd = Round.objects.select_related("site", "contract__client").filter(pk=round_id).first()
    if rnd is None:
        raise ScopeError("That round does not exist.")
    rows = []
    for x in billing_api.lines_for_round(round_id):
        desc = x["class_name"] + (f" ({x['rate_variant']})" if x["rate_variant"] else "")
        rows.append({
            "contract_number": x["contract_number"], "client_wo": x["client_wo"], "contractor_wo": x["contractor_wo"],
            "asset_ref": x["asset_ref"], "class": x["class_name"], "sor_code": x["sor_code"],
            "frequency": x["frequency_code"], "description": desc, "qty": x["qty"], "unit_price": x["unit_price"], "line_total": x["total"],
            "kind": "lump sum" if x["kind"] == "lump_sum" else "per asset",
            "_wos": [x["client_wo"]] if x["client_wo"] else [],
            "contract_name": rnd.contract.name, "round_period": rnd.period_label,
        })
    header = _header(rows, rnd.site, rnd.contract, rnd.period_label, rnd.contract.client)
    header["total"] = sum((r["line_total"] for r in rows), Decimal("0"))
    return Data(rows, header, (rnd.site.code, rnd.period_label), rnd.site.client_id)


def billing_summary(round_id: int) -> Data:
    """One row per (client WO, subsystem, class, frequency, variant, unit price, SOR code) over the round's
    per-asset billing lines (4a4 brief 6.2); sorted by client WO, subsystem, class, frequency months."""
    rnd = Round.objects.select_related("site", "contract__client").filter(pk=round_id).first()
    if rnd is None:
        raise ScopeError("That round does not exist.")
    groups: dict[tuple, dict] = {}
    for x in billing_api.lines_for_round(round_id):
        if x["kind"] != "asset":  # per-asset lines only; lump sums are not summarised
            continue
        key = (x["client_wo"], x["subsystem_name"], x["class_name"], x["frequency_months"], x["frequency_code"],
               x["rate_variant"], x["unit_price"], x["sor_code"])
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "client_wo": x["client_wo"], "contractor_wo": x["contractor_wo"], "contract_number": x["contract_number"],
                "subsystem": x["subsystem_name"], "class": x["class_name"], "frequency": x["frequency_code"],
                "variant": x["rate_variant"], "sor_code": x["sor_code"], "rate_description": x["rate_description"],
                "count": 0, "unit_price": x["unit_price"], "total": Decimal("0"),
                "_months": x["frequency_months"],
                "_wos": [x["client_wo"]] if x["client_wo"] else [],
                "contract_name": rnd.contract.name, "round_period": rnd.period_label,
            }
        g["count"] += x["qty"]
        g["total"] += x["total"]
    # ties on WO, subsystem, class and frequency: variant (blank first, then by name), then unit price (brief 6.2)
    out = sorted(groups.values(), key=lambda g: (g["client_wo"], g["subsystem"], g["class"], g["_months"],
                                                 bool(g["variant"]), g["variant"] or "", g["unit_price"], g["sor_code"]))
    header = _header(out, rnd.site, rnd.contract, rnd.period_label, rnd.contract.client)
    header["total"] = sum((r["total"] for r in out), Decimal("0"))
    return Data(out, header, (rnd.site.code, rnd.period_label), rnd.site.client_id)


def _summary_rows(counts, site_names: dict, contract, period: str) -> list[dict]:
    return [{
        "site_code": c["site_code"], "site_name": site_names.get(c["site_code"], ""), "client_wo": c["client_wo"],
        "subsystem": c["subsystem"], "class": c["class_name"], "frequency": c["frequency_code"],
        "serviced": int(c["serviced"]), "passed": int(c["passed"]), "failed": int(c["failed"]),
        "not_tested": int(c["not_tested"]),
        "contract_number": contract.number if contract else "", "contract_name": contract.name if contract else "",
        "round_period": period,
        "_wos": [c["client_wo"]] if c["frequency_code"] != "-" and c["client_wo"] else [],
    } for c in counts]


def service_summary_rows(client_id: int, contract_id=None, site_ids=None, date_from=None, date_to=None) -> list[dict]:
    """The Service summary report's rows for a client (4a8 A5): counts over its sites, one dict per count row."""
    contract = Contract.objects.filter(pk=contract_id, client_id=client_id).first() if contract_id else None
    counts = returns_api.service_counts(client_id, contract_id, site_ids, date_from, date_to)
    names = dict(Site.objects.filter(client_id=client_id).values_list("code", "name"))
    return _summary_rows(counts, names, contract, "")


def service_summary(scope: dict) -> Data:
    """The Service summary (4a5-1 brief 4.3, 7.14): returns.api.service_counts rows, sorted as the report sorts
    them. Scope {round_id} counts one round's results; {site_id, contract_id=None} counts all results of the site's
    rounds (the report's own counts, narrowed to the site and, if given, the contract). Counts are numbers."""
    if scope.get("round_id"):
        rnd = Round.objects.select_related("site", "contract__client").filter(pk=scope["round_id"]).first()
        if rnd is None:
            raise ScopeError("That round does not exist.")
        site, contract, period, round_id = rnd.site, rnd.contract, rnd.period_label, rnd.pk
    else:
        site = Site.objects.select_related("client").filter(pk=scope.get("site_id")).first()
        if site is None:
            raise ScopeError("That site does not exist.")
        contract = Contract.objects.select_related("client").filter(pk=scope["contract_id"]).first() \
            if scope.get("contract_id") else None
        if scope.get("contract_id") and (contract is None or contract.client_id != site.client_id):
            raise ScopeError("That contract does not exist for the site's client.")
        period, round_id = "", None
    counts = returns_api.service_counts(site.client_id, contract.pk if contract else None, [site.pk],
                                        round_id=round_id)
    rows = _summary_rows(counts, {site.code: site.name}, contract, period)
    header = _header(rows, site, contract, period, site.client)
    return Data(rows, header, (site.code, period or date.today().isoformat()), site.client_id)


# -- header cells ---------------------------------------------------------------------------------
def _one_or_various(values) -> str:
    distinct = []
    for v in values:
        t = text_of(v)
        if t and t not in distinct:
            distinct.append(t)
    if not distinct:
        return ""
    return distinct[0] if len(distinct) == 1 else VARIOUS


def _header(rows, site, contract, period, client, use_last=False) -> dict:
    """Values of the header sources (brief 2.6). A source with more than one distinct value over the rows is
    `Various`; when every value is blank the header is left blank (10.17)."""
    def over_rows(key, fallback):
        values = [r.get(key, "") for r in rows]
        return _one_or_various(values) if any(text_of(v) for v in values) else fallback

    wos = [w for r in rows for w in r.get("_wos", [])]
    dates = [r["date_serviced"] for r in rows if isinstance(r.get("date_serviced"), date)]
    if use_last:
        dates += [r["last_serviced"] for r in rows if isinstance(r.get("last_serviced"), date)]
    return {
        "client_name": client.name,
        "site_name": site.name, "site_code": site.code,
        "contract_number": over_rows("contract_number", contract.number if contract else ""),
        "contract_name": over_rows("contract_name", contract.name if contract else ""),
        "round_period": over_rows("round_period", period),
        "work_orders": list(dict.fromkeys(w for w in wos if w)),  # plain list; the cell joins it (4a7 brief 1.1)
        "date_serviced": max(dates) if dates else "",
        "report_date": date.today(),
        "row_count": len(rows),
    }


def build(kind: str, scope: dict, leave_out=None) -> Data:
    """`leave_out` (source key, values) drops matching rows of the asset kinds before the header is computed."""
    if kind == kinds.ROUND_HANDOVER:
        return round_handover(scope.get("round_id"), leave_out)
    if kind == kinds.ASSET_REGISTER:
        return asset_register(scope.get("site_id"), scope.get("contract_id"), leave_out, scope.get("asset_filters"))
    if kind == kinds.DEFECTS:
        return defects(scope, leave_out)
    if kind == kinds.QUOTE:
        return quote_defects(scope, leave_out)
    if kind == kinds.BILLING_SUMMARY:
        return billing_summary(scope.get("round_id"))
    if kind == kinds.SERVICE_SUMMARY:
        return service_summary(scope)
    return billing(scope.get("round_id"))


def asset_row(asset_id: int) -> dict:
    """The source row of one asset (the Asset lookup card, 4a8 B3): the register's row with its work orders and
    last serviced date."""
    asset = Asset.objects.select_related("location", "site", "asset_class__group").get(pk=asset_id)
    frequencies = list(Frequency.objects.values_list("pk", flat=True))
    wos = rules_api.asset_work_orders(asset.site_id, _wo_items([asset]), frequencies, date.today())
    served = returns_api.last_serviced([asset.pk])
    return AssetValues(asset.site.client_id).values(asset, wos.get(asset.pk, []), served.get(asset.pk))
