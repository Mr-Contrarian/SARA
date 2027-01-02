"""Report pages, Excel exports and the billing CSV (stage 4 brief 6)."""
from datetime import date
from decimal import Decimal

from django.urls import reverse
from django.core.exceptions import PermissionDenied
from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

import sara.modules.billing.api as billing_api
from sara.core import asset_filters, registry
from sara.core.models import ClassGroup, Field, Round
from sara.core.roles import require_perm

from . import api, data
from .excel import billing_csv, cell_text, workbook_bytes
from .pdf import report_pdf

HELP_KEYS = {"asset_register": "reports.asset-register", "assurance": "reports.assurance-report",
             "defects": "reports.defect-report", "billing": "reports.billing-report",
             "service_summary": "reports.service-summary"}
TEMPLATE_KINDS = {"asset_register": "asset_register", "assurance": "round_handover", "defects": "defects",
                  "billing": "billing"}  # the Service summary has no round filter: its template fill is by round
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PAGE_ROWS = 100  # rows a page on screen; Excel and PDF carry every row
LAYOUT_REPORTS = ("asset_register", "assurance", "defects", "service_summary")


def is_viewer(user) -> bool:
    """A Viewer sees customer reports only (brief 6.2)."""
    names = set(user.groups.values_list("name", flat=True))
    return not user.is_superuser and "Admin" not in names and "Coordinator" not in names


def is_admin(user) -> bool:
    """Only an Admin may add or see the internal asset ref in a report (4a8 A4)."""
    return user.is_superuser or user.groups.filter(name="Admin").exists()


def _layout_id(request):
    return _int(request, "layout")


def _who(request) -> dict:
    """The audience and layout keywords every layout report takes."""
    return {"customer": audience(request) == "customer", "admin": is_admin(request.user),
            "layout_id": _layout_id(request)}


def audience(request) -> str:
    if is_viewer(request.user):
        return "customer"
    return "customer" if request.GET.get("view") == "customer" else "internal"


def _int(request, name):
    try:
        return int(request.GET.get(name, ""))
    except ValueError:
        return None


def _provider(key):
    provider = api.provider(key)
    if provider is None:
        raise Http404("This report is not available.")
    return provider


def _choices(request, name, choices):
    """A filter select: (name, [(value, label)], selected value)."""
    return {"name": name, "choices": choices, "value": request.GET.get(name, "")}


def _client_of_site(site_id):
    from sara.core.models import Site

    return Site.objects.filter(pk=site_id).values_list("client_id", flat=True).first() if site_id else None


def _client_of_round(round_id):
    return Round.objects.filter(pk=round_id).values_list("site__client_id", flat=True).first() if round_id else None


def _layout_filter(request, key, client_id):
    """The Layout select of a layout report: the client's default and its saved copies (4a8 A3)."""
    layouts = registry.module_api("report_layouts").layouts_for(client_id, key) if client_id else []
    if len(layouts) < 2:
        return None
    return dict(_choices(request, "layout", [(str(t.pk), t.name) for t in layouts if not t.is_default]),
                label="Layout", blank="Default")


def _paginate(request, report):
    """The first section's rows a page at a time (100 a page); the other sections are small. Returns the page dict."""
    if report is None or not report["sections"]:
        return None
    section = report["sections"][0]
    total = len(section["rows"])
    pages = max(1, -(-total // PAGE_ROWS))
    number = min(max(_int(request, "page") or 1, 1), pages)
    start = (number - 1) * PAGE_ROWS
    section["bold"] = {i - start for i in section["bold"] if start <= i < start + PAGE_ROWS}
    section["rows"] = section["rows"][start:start + PAGE_ROWS]
    prev, nxt = request.GET.copy(), request.GET.copy()
    prev["page"], nxt["page"] = number - 1, number + 1
    return {"number": number, "pages": pages, "total": total, "prev": prev.urlencode() if number > 1 else "",
            "next": nxt.urlencode() if number < pages else ""}


def _page(request, key, title, filters, builder, extra=None, client_id=None):
    provider = _provider(key)
    if key in LAYOUT_REPORTS:
        layout_filter = _layout_filter(request, key, client_id)
        if layout_filter:
            filters = [*filters, layout_filter]
    report = builder() if all(f["value"] for f in filters if f.get("required")) else None
    export = request.GET.get("export")
    if export == "xlsx" and report is not None:
        resp = HttpResponse(workbook_bytes(report), content_type=XLSX)
        resp["Content-Disposition"] = f'attachment; filename="{key}.xlsx"'
        return resp
    if export == "pdf" and report is not None and key in LAYOUT_REPORTS:
        resp = HttpResponse(report_pdf(report), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{key}.pdf"'
        return resp
    paging = _paginate(request, report) if key in LAYOUT_REPORTS else None
    edit_url = ""
    if key in LAYOUT_REPORTS and client_id and request.user.has_perm("customer_reports.change_customertemplate"):
        from urllib.parse import urlencode
        api = registry.module_api("report_layouts")
        layout = api.report_layout(client_id, key, _layout_id(request))
        base = request.GET.copy()
        for drop in ("page", "export"):
            base.pop(drop, None)
        edit_url = reverse("customer_reports:layout", args=[layout.pk]) + "?" + urlencode({"q": base.urlencode()})
    query = request.GET.copy()
    query.pop("page", None)
    pdf_query = query.copy()
    pdf_query["export"] = "pdf"
    query["export"] = "xlsx"
    fill_query = request.GET.copy()  # link to the customer template fill screen (a URL, no import; 4a3 10.9)
    for name in ("export", "view", "group_by"):
        fill_query.pop(name, None)
    fill_query["kind"] = TEMPLATE_KINDS.get(key, "")
    ctx = {"fill_query": fill_query.urlencode(), "provider": provider, "title": title, "filters": filters, "report": report, "audience": audience(request),
           "viewer": is_viewer(request.user), "export_query": query.urlencode(), "pdf_query": pdf_query.urlencode(),
           "paging": paging, "edit_layout_url": edit_url, "has_layout": key in LAYOUT_REPORTS, "cell": cell_text,
           "key": key, "extra": extra or {}, "help_key": HELP_KEYS[key]}
    return render(request, "reports/report.html", ctx)


@require_perm("core.view_asset")
def index(request):
    return render(request, "reports/index.html", {"providers": api.available_providers(request.user)})


@require_perm("core.view_asset")
def asset_register(request):
    _provider("asset_register")
    site_id = _int(request, "site")
    filters = [dict(_choices(request, "site", data.sites()), required=True, label="Site")]
    levels = ()
    if site_id:
        from sara.core.models import Location, Site
        site = Site.objects.get(pk=site_id)
        names = [n for n in site.level_names() if n]
        chosen = []
        qs = Location.objects.filter(site_id=site_id)
        for i, name in enumerate(names, start=1):
            filters.append(dict(_choices(request, f"level{i}", [
                (v, v) for v in sorted(set(qs.values_list(f"level{i}", flat=True)) - {""})]), label=name))
            value = request.GET.get(f"level{i}", "")
            chosen.append(value)
            if value:
                qs = qs.filter(**{f"level{i}": value})
        levels = tuple(chosen)
    groups = [(str(g.pk), g.path()) for g in ClassGroup.objects.all()]
    filters.append(dict(_choices(request, "group", groups), label="Class group"))
    filters.append(dict(_choices(request, "status", [("active", "Active"), ("removed", "Removed"),
                                                     ("replaced", "Replaced")]), label="Status"))
    filters.append(dict(_choices(request, "class", asset_filters.class_choices(_int(request, "group"))), label="Class"))
    filters.append(dict(_choices(request, "barcode", asset_filters.BARCODE_CHOICES[1:]), label="Barcode"))
    filters += [{"type": "text", "name": n, "label": label, "value": request.GET.get(n, "")}
                for n, label in (("make", "Make"), ("model", "Model"), ("q", "Find"))]
    return _page(request, "asset_register", "Asset Register", filters, lambda: data.asset_register(
        site_id, levels=levels, group_id=_int(request, "group"), status=request.GET.get("status", ""),
        asset_filters=asset_filters.parse(request.GET), **_who(request)), client_id=_client_of_site(site_id))


@require_perm("core.view_asset")
def assurance(request):
    _provider("assurance")
    rid = _int(request, "round")
    filters = [dict(_choices(request, "round", data.rounds()), required=True, label="Round"),
               dict(_choices(request, "group_by", [("date", "Date serviced"), ("technician", "Technician initials")]),
                    label="Group by")]
    return _page(request, "assurance", "Assurance Report", filters,
                 lambda: data.assurance(rid, group_by=request.GET.get("group_by", ""), **_who(request)),
                 client_id=_client_of_round(rid))


@require_perm("core.view_asset")
def defects(request):
    _provider("defects")
    site_id = _int(request, "site")
    status = request.GET.get("status", data.DEFAULT_STATUS) if request.GET else data.DEFAULT_STATUS
    filters = [dict(_choices(request, "site", data.sites()), required=True, label="Site")]
    building = ""
    if site_id:
        from sara.core.models import Location
        filters.append(dict(_choices(request, "contract", data.contracts_at_site(site_id)), label="Contract"))
        filters.append(dict(_choices(request, "group", [(str(g.pk), g.path()) for g in ClassGroup.objects.all()]),
                            label="Class group"))
        filters.append(dict(_choices(request, "building", [
            (v, v) for v in sorted(set(Location.objects.filter(site_id=site_id).values_list("level1", flat=True)) - {""})]),
            label="Building"))
        building = request.GET.get("building", "")
    filters.append(dict(_choices(request, "status", [(data.DEFAULT_STATUS, "Open, quoted and approved"), ("open", "Open"), ("quoted", "Quoted"),
                                                     ("approved", "Approved"), ("rectified", "Rectified"),
                                                     ("closed", "Closed")]),
                        label="Status", default=data.DEFAULT_STATUS))
    filters[-1]["value"] = status
    filters.append(dict(_choices(request, "priority", data.PRIORITY_CHOICES), label="Priority"))
    return _page(request, "defects", "Defect Report", filters, lambda: data.defects(
        site_id, contract_id=_int(request, "contract"), group_id=_int(request, "group"), building=building,
        status=status, max_rank=_int(request, "priority"), **_who(request)), client_id=_client_of_site(site_id),
        extra={"ticks": _ticks(request, site_id, status, building)})


def _ticks(request, site_id, status, building):
    """The defects this report lists, for the Mark rectified tick boxes (staff who may change defects only)."""
    if not site_id or not request.user.has_perm("core.change_defect"):
        return []
    items = data._defect_items(site_id, contract_id=_int(request, "contract"), group_id=_int(request, "group"),
                               building=building, status=status, max_rank=_int(request, "priority"))
    return [(d.pk, d.number, d.description, d.get_status_display()) for d in items
            if d.status in ("open", "quoted", "approved")]


@require_perm("billing.view_billingline")
def billing(request):
    _provider("billing")
    rid = _int(request, "round")
    if request.method == "POST":
        return _price_again(request)
    if request.GET.get("export") == "csv" and rid:
        lines = billing_api.lines_for_round(rid)
        billing_api.mark_exported(rid)
        resp = HttpResponse(billing_csv(lines), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="billing-{rid}.csv"'
        return resp
    filters = [dict(_choices(request, "round", data.rounds()), required=True, label="Round")]
    query = request.GET.copy()
    query["export"] = "csv"
    unpriced = len(billing_api.unpriced_links(rid)) if rid else 0
    can_price = unpriced and _can_price(request.user)
    return _page(request, "billing", "Billing Report", filters, lambda: data.billing(rid),
                 extra={"csv_query": query.urlencode(), "price_again": bool(can_price),
                        "round_id": rid})


def _price_again(request):
    """Price again (4a5-1f brief 1.5): bill the links that have a rate now; never a second line."""
    if not _can_price(request.user):
        raise PermissionDenied
    rid = int(request.POST.get("round") or 0)
    if not Round.objects.filter(pk=rid).exists():
        raise Http404
    written = billing_api.price_again(rid, request.user)
    left = len(billing_api.unpriced_links(rid))
    messages.success(request, f"Priced again: {written} line(s) added; {left} still without a rate.")
    return redirect(f"{request.path}?round={rid}")


def _date(request, name):
    try:
        return date.fromisoformat(request.GET.get(name, ""))
    except ValueError:
        return None


@require_perm("core.view_asset")
def service_summary(request):
    _provider("service_summary")
    client_id = _int(request, "client")
    filters = [dict(_choices(request, "client", data.clients()), required=True, label="Client")]
    site_ids = []
    if client_id:
        filters.append(dict(_choices(request, "contract", data.contracts_of_client(client_id)), label="Contract"))
        site_ids = [int(v) for v in request.GET.getlist("sites") if v.isdigit()]
        filters.append({"name": "sites", "choices": data.sites_of_client(client_id), "label": "Sites",
                        "multiple": True, "values": [str(v) for v in site_ids]})
    filters.append({"name": "date_from", "label": "Date from", "type": "date", "value": request.GET.get("date_from", "")})
    filters.append({"name": "date_to", "label": "Date to", "type": "date", "value": request.GET.get("date_to", "")})
    return _page(request, "service_summary", "Service summary", filters, lambda: data.service_summary(
        client_id, contract_id=_int(request, "contract"), site_ids=site_ids, date_from=_date(request, "date_from"),
        date_to=_date(request, "date_to"), **_who(request)), client_id=client_id)


def _can_price(user) -> bool:
    """Price again needs `returns.change_return` and `billing.view_billingline` (4a5-1f brief 1.5)."""
    return user.has_perm("returns.change_return") and user.has_perm("billing.view_billingline")
