"""Report data source of quotes (spec 10 "report data sources", 11a rule 7).

Registered in `sara_module["data_sources"]` and resolved by the registry; customer_reports never imports quotes.
`quote_rows(quote_id)` returns the per-defect cost values worked out from the quote's lines, the header values and
the notes for the fill report. Only issued, approved or draft quotes may be filled (a draft is marked `draft`)."""
from __future__ import annotations

from decimal import Decimal

from . import builder
from .models import Quote, QuoteLine

FILLABLE = (Quote.Status.DRAFT, Quote.Status.ISSUED, Quote.Status.APPROVED)


def fillable(quote: Quote, preview: bool = False) -> str:
    """The reason a quote cannot be filled, or an empty string."""
    if quote.status == Quote.Status.DRAFT:
        return "" if preview else "A draft quote is filled only as a Preview."
    if quote.status in FILLABLE:
        return ""
    return f"A {quote.get_status_display().lower()} quote cannot be filled."


def _money(value) -> Decimal:
    return builder.money(value)


def _labour(lines):
    hours = sum((ln.billed_hours or Decimal("0") for ln in lines), Decimal("0"))
    total = sum((ln.line_total for ln in lines), Decimal("0"))
    rates = {ln.unit_price for ln in lines}
    rate = _money(total / hours) if len(rates) > 1 and hours else (lines[0].unit_price if lines else "")
    return hours, rate, total, len(rates) > 1


def _part_values(lines):
    if not lines:
        return "", "", Decimal("0"), False
    total = sum((ln.line_total for ln in lines), Decimal("0"))
    if len(lines) == 1:
        return lines[0].qty, lines[0].unit_price, total, False
    return Decimal("1"), total, total, True


def quote_rows(quote_id: int, preview: bool = False) -> dict:
    """{"defects": [{defect_id, quote_*: value, "_notes": [str]}] in the quote's defect order, "header": {...}, "status": str}.

    Raises ValueError (message fit to show) when the quote cannot be filled."""
    quote = Quote.objects.select_related("contract__client", "site").filter(pk=quote_id).first()
    if quote is None:
        raise ValueError("That quote does not exist.")
    why = fillable(quote, preview)
    if why:
        raise ValueError(why)
    by_defect: dict = {}
    for ln in quote.lines.select_related("rate_line"):
        by_defect.setdefault(ln.defect_id, []).append(ln)
    out = []
    for qd in quote.quote_defects.all():
        lines = by_defect.get(qd.defect_id, [])
        of = lambda kind: [ln for ln in lines if ln.kind == kind]  # noqa: E731
        notes = []
        hours, rate, labour_total, mixed = _labour(of("labour"))
        if mixed:
            notes.append("labour lines have different rates; the hours-weighted rate is shown")
        qty, unit, material_total, several = _part_values(of("part"))
        if several:
            notes.append("several part lines; quantity 1 and the summed price are shown")
        rem = of("remedial")
        if len(rem) > 1:
            notes.append("several remedial lines; their codes and descriptions are listed and the rates summed")
        hire_total = sum((ln.line_total for ln in of("hire")), Decimal("0"))
        out.append({
            "defect_id": qd.defect_id,
            "quote_labour_hours": hours if of("labour") else "",
            "quote_labour_rate": rate,
            "quote_labour_total": labour_total if of("labour") else "",
            "quote_material_qty": qty, "quote_material_unit_cost": unit,
            "quote_material_total": material_total if of("part") else "",
            # plain lists; the column's Join with puts them in one cell (4a7 brief 1.1)
            "quote_parts_description": [ln.description for ln in of("part") if ln.description],
            "quote_sor_code": [ln.rate_line.sor_code for ln in rem if ln.rate_line_id and ln.rate_line.sor_code],
            "quote_sor_description": [ln.description for ln in rem if ln.description],
            "quote_sor_rate": sum((ln.line_total for ln in rem), Decimal("0")) if rem else "",
            "quote_hire": hire_total if of("hire") else "",
            "quote_defect_total": sum((ln.line_total for ln in lines), Decimal("0")),
            "quote_when": qd.when_completed,
            "quote_notes": "",
            "_notes": notes,
        })
    totals = builder.quote_totals(quote)
    header = {
        "quote_number": quote.number, "quote_client_ref": quote.client_ref,
        "quote_issued_on": quote.issued_on or "", "quote_valid_until": quote.valid_until or "",
        "quote_total_ex_gst": totals.ex_gst, "quote_gst": totals.gst, "quote_total": totals.total,
    }
    return {"defects": out, "header": header, "draft": quote.status == Quote.Status.DRAFT,
            "site_id": quote.site_id, "contract_id": quote.contract_id, "client_id": quote.contract.client_id}


def fillable_quotes(client_id: int) -> list[dict]:
    """Quotes of a client that may be filled: [{id, number, status, site_id, draft}] newest first."""
    qs = Quote.objects.filter(contract__client_id=client_id, status__in=FILLABLE).order_by("-id")
    return [{"id": q.pk, "number": q.number, "status": q.status, "site_id": q.site_id,
             "draft": q.status == Quote.Status.DRAFT} for q in qs]


def quote_client(quote_id) -> int | None:
    """The client id of a quote (the fill screen picks the client's templates with it)."""
    return Quote.objects.filter(pk=quote_id).values_list("contract__client_id", flat=True).first()
