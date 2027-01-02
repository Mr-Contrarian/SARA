"""The fill screen (stage 4a3 brief 4, 10.9, 10.10): pick a template, give the scope, download the filled file.

The report pages link here with their current scope in the query string; no module imports this one.
"""
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.text import get_valid_filename

from sara.core import asset_filters, registry
from sara.core.models import Contract, Round, Site
from sara.core.roles import require_perm

from . import api, kinds
from .errors import FillRefused
from .models import CustomerTemplate, TemplateFill

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CHANGE = "customer_reports.change_customertemplate"
SESSION_KEY = "customer_reports_last_fill"
ROUND_KINDS = kinds.ROUND_KINDS


def _int(source, name):
    try:
        return int(source.get(name, ""))
    except (TypeError, ValueError):
        return None


def scope_from(kind: str, source) -> dict:
    """The api scope for `kind` from request parameters (the report pages' own names)."""
    if kind == kinds.QUOTE:  # one quote (the quote record links here); a draft fills only as a Preview
        quote = _int(source, "quote")
        return {"quote_id": quote, "preview": bool(source.get("preview"))} if quote else {}
    if kind in ROUND_KINDS:
        if _int(source, "round"):
            return {"round_id": _int(source, "round")}
        if kind == kinds.SERVICE_SUMMARY and _int(source, "site"):  # the site's rounds, all results (4a5-1 7.14)
            return {"site_id": _int(source, "site"), "contract_id": _int(source, "contract")}
        return {}
    site = _int(source, "site")
    if not site:
        return {}
    scope = {"site_id": site, "contract_id": _int(source, "contract")}
    if kind == kinds.ASSET_REGISTER:
        scope["asset_filters"] = asset_filters.parse(source)
    if kind == kinds.DEFECTS:
        scope.update(group_id=_int(source, "group"), building=source.get("building", ""),
                     status=source.get("status") or kinds.DEFAULT_DEFECT_STATUS, max_rank=_int(source, "priority"))
    return scope


def scope_client_id(kind: str, scope: dict):
    if kind == kinds.QUOTE:
        src = registry.data_source(kinds.QUOTE)
        return src["client"](scope.get("quote_id")) if src and src["client"] else None
    if kind in ROUND_KINDS and scope.get("round_id"):
        rnd = Round.objects.select_related("site").filter(pk=scope.get("round_id")).first()
        return rnd.site.client_id if rnd else None
    site = Site.objects.filter(pk=scope.get("site_id")).first()
    return site.client_id if site else None


def _context(request, source, error="", report=None):
    kind = source.get("kind", "")
    if kind not in kinds.KIND_LABELS:
        kind = ""
    scope = scope_from(kind, source) if kind else {}
    client_id = scope_client_id(kind, scope) if scope else None
    templates = list(CustomerTemplate.objects.filter(client_id=client_id, kind=kind, active=True, layout_report="")) if client_id else []
    ctx = {"kinds": kinds.KIND_CHOICES, "kind": kind, "kind_label": kinds.KIND_LABELS.get(kind, ""),
           "scope": scope, "templates": templates, "template_id": _int(source, "template"), "error": error,
           "report": report, "values": {k: source.get(k, "") for k in (
               "round", "site", "contract", "group", "building", "status", "priority", "quote", "preview", *asset_filters.PARAMS)}}
    if kind in ROUND_KINDS:
        ctx["rounds"] = [(r.pk, str(r)) for r in Round.objects.select_related("site", "contract").filter(
            status__in=[Round.Status.APPROVED, Round.Status.CLOSED]).order_by("site__code", "period_label")]
        if kind == kinds.SERVICE_SUMMARY:  # or one site: all results of its rounds
            ctx["sites"] = [(s.pk, f"{s.code} {s.name}") for s in Site.objects.order_by("code")]
    elif kind == kinds.QUOTE:
        pass  # the quote comes from the quote record's link; its client picks the templates
    elif kind:
        ctx["sites"] = [(s.pk, f"{s.code} {s.name}") for s in Site.objects.order_by("code")]
        ctx["contracts"] = [(c.pk, f"{c.number or c.pk} {c.name}") for c in Contract.objects.order_by("number")]
    return ctx


@require_perm(CHANGE)
def missing(request):
    """The last fill's missing-required-details list as a CSV (4a5-2 brief 1.4)."""
    import csv

    fill_row = TemplateFill.objects.filter(pk=request.session.get(SESSION_KEY)).first()
    items = (fill_row.report or {}).get("missing", []) if fill_row else []
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="missing-required-details.csv"'
    out = csv.writer(resp)
    out.writerow(["Asset ref", "Site asset ref", "Class", "Missing"])
    for m in items:
        out.writerow([m["asset_ref"], m["site_ref"], m["class"], m["missing"]])
    return resp


@require_perm(CHANGE)
def fill(request):
    if request.method == "POST":
        kind = request.POST.get("kind", "")
        if kind in kinds.BILLING_KINDS and not request.user.has_perm("billing.view_billingline"):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        scope = scope_from(kind, request.POST)
        template = CustomerTemplate.objects.filter(pk=_int(request.POST, "template"), kind=kind, active=True, layout_report="").first()
        if template is None:
            return render(request, "customer_reports/fill.html", _context(
                request, request.POST, "Choose a customer template."))
        try:
            blob, report = api.fill(template.pk, scope, user=request.user)
        except FillRefused as exc:
            return render(request, "customer_reports/fill.html", _context(request, request.POST, str(exc)))
        last = TemplateFill.objects.filter(template=template, user=request.user).order_by("-id").first()
        request.session[SESSION_KEY] = last.pk if last else None
        resp = HttpResponse(blob, content_type=XLSX)
        resp["Content-Disposition"] = f'attachment; filename="{get_valid_filename(report["file_name"])}"'
        return resp
    report = None
    if request.GET.get("report") == "last":
        fill_row = TemplateFill.objects.select_related("template").filter(pk=request.session.get(SESSION_KEY)).first()
        report = {"template": fill_row.template.name, "version": fill_row.template_version,
                  **fill_row.report} if fill_row else None
    return render(request, "customer_reports/fill.html", _context(request, request.GET, report=report))
