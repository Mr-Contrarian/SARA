"""Quote Builder views (stage 4c): list, new quote, quote record, PDF and Excel."""
from __future__ import annotations

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import NoReverseMatch, reverse

import sara.modules.pricing.api as pricing
from sara.core import defects as core_defects, filterbar, lists, screens
from sara.core.models import ClassGroup, Contract, Defect, Round, Site, SeverityLevel
from sara.core.filenames import safe_name
from sara.core.roles import require_perm

from . import builder, outputs
from .models import Quote, QuoteLine
from .screens import QUOTE_RECORD, QUOTES, TONES, register_all

register_all()
CRUMBS = [("Quotes", "/quotes/")]


def _contract_options():
    return [(c.pk, f"{c.client.code} / {c.number}") for c in Contract.objects.select_related("client")]


@require_perm("quotes.view_quote")
def quotes(request):
    builder.expire_due()
    bar = filterbar.Bar(request, [
        filterbar.Select("contract", "Contract", _contract_options()),
        filterbar.Select("site", "Site", [(s.pk, s.code) for s in Site.objects.all()]),
        filterbar.Select("status", "Status", list(Quote.Status.choices)),
    ], text_label="Search quotes")
    qs = Quote.objects.select_related("contract__client", "site").annotate(subtotal=Sum("lines__line_total"))
    if bar.int("contract"):
        qs = qs.filter(contract_id=bar.int("contract"))
    if bar.int("site"):
        qs = qs.filter(site_id=bar.int("site"))
    if bar["status"] in Quote.Status.values:
        qs = qs.filter(status=bar["status"])
    if bar.text:
        qs = qs.filter(Q(number__icontains=bar.text) | Q(client_ref__icontains=bar.text))
    actions = []
    if request.user.has_perm("quotes.add_quote"):
        actions.append({"label": "New quote", "url": reverse("quotes:quote_new"), "primary": True})
    return lists.serve(request, QUOTES, qs.order_by("-pk"), filters_html=bar.html(), actions=actions,
                       empty="No quotes match.")


@require_perm("quotes.add_quote")
def quote_new(request):
    get = request.POST if request.method == "POST" else request.GET
    contract = Contract.objects.select_related("client").filter(pk=_int(get.get("contract"))).first()
    sites = Site.objects.filter(client_id=contract.client_id) if contract else Site.objects.none()
    site = sites.filter(pk=_int(get.get("site"))).first()
    ctx = {"crumbs": CRUMBS, "contracts": Contract.objects.select_related("client"), "sites": sites,
           "contract": contract, "site": site}
    if contract and site:
        f = {k: _int(get.get(k)) for k in ("round", "subsystem", "group", "severity")}
        if request.method == "POST" and request.POST.get("create"):
            try:
                quote = builder.create_quote(contract, site, [int(x) for x in request.POST.getlist("defect") if x.isdigit()])
            except ValidationError as e:
                messages.error(request, "; ".join(e.messages))
            else:
                messages.success(request, f"Quote {quote.number} created.")
                return redirect("quotes:quote_record", pk=quote.pk)
        addable, inspect = builder.available_defects(
            contract, site, round_id=f["round"], subsystem_id=f["subsystem"], group_id=f["group"],
            severity_id=f["severity"])
        ctx.update(addable=addable, inspect=inspect, f=f,
                   rounds=Round.objects.filter(site=site, contract=contract),
                   subsystems=ClassGroup.objects.filter(parent__isnull=True), groups=ClassGroup.objects.all(),
                   severities=SeverityLevel.objects.all())
    return render(request, "quotes/new.html", ctx)


def _int(value):
    return int(value) if value and str(value).isdigit() else None


def _quote_for(pk, *, select=True):
    return get_object_or_404(Quote.objects.select_related("contract__client", "site"), pk=pk)


def _do(request, quote):
    """One posted action of the record; returns a redirect or None."""
    act, post = request.POST.get("_action", ""), request.POST
    try:
        if act == "header":
            builder.update_header(quote, client_ref=post.get("client_ref", ""), notes=post.get("notes", ""))
        elif act == "add_defects":
            n = builder.add_defects(quote, [int(x) for x in post.getlist("defect") if x.isdigit()])
            messages.success(request, f"{n} defect(s) added.")
        elif act == "remove_defect":
            builder.remove_defect(quote, int(post.get("defect", 0)))
        elif act == "when_completed":
            builder.set_when_completed(quote, int(post.get("defect", 0)), post.get("when_completed", ""))
        elif act == "add_line":
            builder.add_line(quote, post.get("kind", ""), defect_id=_int(post.get("defect")), qty=post.get("qty") or "1",
                             rate_line_id=_int(post.get("rate_line")), role_id=_int(post.get("role")),
                             work_type_id=_int(post.get("work_type")), hours=post.get("hours"),
                             description=post.get("description", ""), cost=post.get("cost"))
        elif act == "remove_line":
            builder.remove_line(quote, int(post.get("line", 0)))
        elif act == "reprice":
            changes = builder.reprice(quote)
            messages.success(request, "Repriced: " + ("; ".join(
                f"{ln.description or ln.kind}: {old:,.2f} -> {new:,.2f}" for ln, old, new in changes)
                if changes else "no line changed."))
        elif act == "issue":
            builder.issue(quote)
            messages.success(request, f"Quote {quote.number} issued, valid until {quote.valid_until}.")
        elif act == "approve":
            builder.approve(quote)
            messages.success(request, f"Quote {quote.number} approved.")
        elif act == "rectify":
            if not request.user.has_perm("core.change_defect"):
                from django.core.exceptions import PermissionDenied
                raise PermissionDenied
            marked, skipped = core_defects.mark_rectified_many(
                [qd.defect_id for qd in quote.quote_defects.all()], request.user)
            messages.success(request, f"{len(marked)} defect(s) marked rectified.")
            for text in skipped:
                messages.error(request, text)
        elif act == "reject":
            builder.reject(quote)
            messages.success(request, f"Quote {quote.number} rejected; its defects are open again.")
        else:
            raise Http404
    except ValidationError as e:
        messages.error(request, "; ".join(e.messages))
    except (ValueError, TypeError):
        messages.error(request, "That value could not be read.")
    return redirect("quotes:quote_record", pk=quote.pk)


@require_perm("quotes.view_quote")
def quote_record(request, pk):
    quote = _quote_for(pk)
    builder.expire_if_due(quote)
    can_change = request.user.has_perm("quotes.change_quote")
    if request.method == "POST":
        if not can_change:
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied
        return _do(request, quote)
    draft = quote.status == Quote.Status.DRAFT and can_change
    quote_defects = list(quote.quote_defects.select_related(
        "defect__asset__asset_class", "defect__asset__location", "defect__location", "defect__severity"))
    lines = list(quote.lines.select_related("rate_line__asset_class", "labour_role", "work_type"))
    by_defect = {}
    for ln in lines:
        by_defect.setdefault(ln.defect_id, []).append(ln)
    sections = [{"qd": qd, "heading": outputs.defect_heading(qd.defect), "lines": by_defect.get(qd.defect_id, [])}
                for qd in quote_defects]
    ctx = {"quote": quote, "draft": draft, "can_change": can_change, "sections": sections,
           "general": by_defect.get(None, []), "totals": builder.quote_totals(quote)}
    if draft:
        labour = pricing.labour_options()
        ctx.update(rate_lines=pricing.list_remedial_rate_lines(quote.contract_id), roles=labour["roles"],
                   work_types=labour["work_types"], kinds=QuoteLine.Kind.choices)
        addable, inspect = builder.available_defects(quote.contract, quote.site) if quote.site_id else ([], [])
        ctx["addable"] = [d for d, why in addable if not why]
    actions = [{"label": "PDF", "url": reverse("quotes:quote_pdf", args=[quote.pk]), "method": "get"},
               {"label": "Excel", "url": reverse("quotes:quote_xlsx", args=[quote.pk]), "method": "get"}]
    if request.user.has_perm("customer_reports.change_customertemplate"):
        try:  # the customer's own defect template, filled with this quote's costs (spec 10)
            fill_url = reverse("customer_reports:fill")
        except NoReverseMatch:
            fill_url = ""
        if fill_url:
            preview = "&preview=1" if quote.status == Quote.Status.DRAFT else ""
            actions.append({"label": "Fill customer template" + (" (Preview)" if preview else ""),
                            "url": f"{fill_url}?kind=quote&quote={quote.pk}{preview}", "method": "get"})
    if can_change:
        url = request.path
        if quote.status == Quote.Status.DRAFT:
            actions.append({"label": "Issue", "url": url, "method": "post", "primary": True, "action": "issue"})
        if quote.status == Quote.Status.ISSUED:
            actions += [{"label": "Approve", "url": url, "method": "post", "primary": True, "action": "approve"},
                        {"label": "Reject", "url": url, "method": "post", "action": "reject"}]
        if quote.status in (Quote.Status.ISSUED, Quote.Status.APPROVED) and request.user.has_perm("core.change_defect"):
            actions.append({"label": "Mark this quote's defects rectified", "url": url, "method": "post",
                            "action": "rectify"})
    return screens.render_record(
        request, QUOTE_RECORD, ctx, title=f"Quote {quote.number}",
        badge={"label": quote.get_status_display(), "tone": TONES.get(quote.status, "neutral")},
        actions=actions, crumbs=CRUMBS)


def _printable(request, pk):
    quote = _quote_for(pk)
    if quote.status == Quote.Status.DRAFT and not request.user.has_perm("quotes.change_quote"):
        raise Http404
    return quote


@require_perm("quotes.view_quote")
def quote_pdf(request, pk):
    quote = _printable(request, pk)
    response = HttpResponse(outputs.pdf(quote), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{safe_name(f'quote-{quote.number}.pdf')}"'
    return response


@require_perm("quotes.view_quote")
def quote_xlsx(request, pk):
    quote = _printable(request, pk)
    response = HttpResponse(outputs.xlsx(quote), content_type=(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
    response["Content-Disposition"] = f'attachment; filename="{safe_name(f'quote-{quote.number}.xlsx')}"'
    return response
