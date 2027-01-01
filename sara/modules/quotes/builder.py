"""Quote Builder rules (stage 4c section 2): building, pricing, totals and status changes of a quote.

Prices are worked out when a line is saved and stored on it; a later rate change never alters a saved quote.
Only a draft can be edited. Defects move open -> quoted (issue) -> approved (approve); reject or expiry puts them
back to open. Rounding is half up to the cent per line; GST is worked out once on the subtotal."""
from __future__ import annotations

import datetime
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

import sara.modules.pricing.api as pricing
from sara.core import defects as core_defects
from sara.core.models import CompanyDetails, Contract, Defect, Site

from .models import Quote, QuoteCounter, QuoteDefect, QuoteLine

CENT = Decimal("0.01")
LIVE = (Quote.Status.DRAFT, Quote.Status.ISSUED)
D = Defect.Status


class QuoteError(ValidationError):
    """A refused quote action; the message is shown to the user as is."""


def money(value) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


# ---- totals ----

@dataclass
class Totals:
    subtotal: Decimal  # as priced
    gst: Decimal
    total: Decimal  # what the customer pays
    ex_gst: Decimal  # the amount before GST
    setting: str

    @property
    def gst_label(self) -> str:
        return {"exclusive": "GST (added)", "inclusive": "GST (included)"}.get(self.setting, "GST (none)")


def gst_for(subtotal: Decimal, setting: str) -> Decimal:
    rate = Decimal(str(settings.SARA_GST_RATE))
    if setting == "exclusive":
        gst = subtotal * rate
    elif setting == "inclusive":
        gst = subtotal * rate / (1 + rate)
    else:
        gst = Decimal("0")
    return gst.quantize(CENT, rounding=ROUND_HALF_UP)


def totals_for(subtotal: Decimal, setting: str) -> Totals:
    subtotal = money(subtotal)
    gst = gst_for(subtotal, setting)
    total = subtotal + gst if setting == "exclusive" else subtotal
    return Totals(subtotal, gst, total, total - gst, setting)


def quote_totals(quote: Quote) -> Totals:
    subtotal = sum((ln.line_total for ln in quote.lines.all()), Decimal("0"))
    return totals_for(subtotal, quote.contract.gst_setting)


# ---- defects on a quote ----

def defect_site_id(defect: Defect):
    return defect.asset.site_id if defect.asset_id else defect.location.site_id if defect.location_id else None


def live_quote_of(defect_id: int, *, exclude_quote_id: int | None = None):
    """The draft or issued quote a defect is on, or None."""
    qs = QuoteDefect.objects.filter(defect_id=defect_id, quote__status__in=LIVE).select_related("quote")
    if exclude_quote_id:
        qs = qs.exclude(quote_id=exclude_quote_id)
    hit = qs.first()
    return hit.quote if hit else None


def why_not_addable(quote: Quote, defect: Defect) -> str:
    """The reason a defect cannot go on this quote, or an empty string."""
    if defect.needs_inspection:
        return "Needs inspection: to be quoted after inspection."
    if defect.status != D.OPEN:
        return f"Not open (it is {defect.get_status_display().lower()})."
    other = live_quote_of(defect.pk, exclude_quote_id=quote.pk)
    if other:
        return f"Already on quote {other.number}."
    if QuoteDefect.objects.filter(quote=quote, defect=defect).exists():
        return "Already on this quote."
    if quote.site_id and defect_site_id(defect) != quote.site_id:
        return "On a different site."
    if defect.round_id:
        if defect.round.contract_id != quote.contract_id:
            return "From a round of a different contract."
    return ""


def available_defects(contract: Contract, site: Site, *, round_id=None, subsystem_id=None, group_id=None,
                      severity_id=None):
    """(addable, needs_inspection) open defects of the site for the contract, narrowed by the filters.

    addable is a list of (defect, reason_not_addable); reason is empty when the defect can be added."""
    qs = Defect.objects.filter(status=D.OPEN).filter(
        Q(asset__site_id=site.pk) | Q(asset__isnull=True, location__site_id=site.pk)
    ).filter(Q(round__isnull=True) | Q(round__contract_id=contract.pk))
    if round_id:
        qs = qs.filter(round_id=round_id)
    if severity_id:
        qs = qs.filter(severity_id=severity_id)
    groups = {g for g in (subsystem_id, group_id) if g}
    if groups:
        from sara.core.models import ClassGroup
        allowed = None
        for gid in groups:
            ids = {gid} | ClassGroup.objects.get(pk=gid).descendant_ids()
            allowed = ids if allowed is None else allowed & ids
        qs = qs.filter(asset__asset_class__group_id__in=allowed)
    qs = qs.select_related("asset__asset_class__group", "asset__location", "location", "severity", "round")
    qs = qs.order_by("severity__rank", "asset__asset_ref", "pk")
    live = {qd.defect_id: qd.quote.number for qd in
            QuoteDefect.objects.filter(defect__in=qs, quote__status__in=LIVE).select_related("quote")}
    addable, inspect = [], []
    for d in qs:
        if d.needs_inspection:
            inspect.append(d)
        elif d.pk in live:
            addable.append((d, f"Already on quote {live[d.pk]}."))
        else:
            addable.append((d, ""))
    return addable, inspect


# ---- creating and editing ----

def next_number() -> str:
    """Company prefix + a sequence that is never reused (a counter row, locked while it moves)."""
    with transaction.atomic():
        counter, _ = QuoteCounter.objects.select_for_update().get_or_create(pk=1)
        counter.last += 1
        counter.save()
        return f"{CompanyDetails.load().quote_prefix}{counter.last:04d}"


@transaction.atomic
def create_quote(contract: Contract, site: Site, defect_ids) -> Quote:
    if site.client_id != contract.client_id:
        raise QuoteError("The site belongs to a different client than the contract.")
    quote = Quote.objects.create(contract=contract, site=site, number=next_number())
    add_defects(quote, defect_ids)
    return quote


def require_draft(quote: Quote):
    if quote.status != Quote.Status.DRAFT:
        raise QuoteError("Only a draft quote can be edited.")


@transaction.atomic
def add_defects(quote: Quote, defect_ids) -> int:
    """Add the defects; every one must be addable (nothing is added if one is refused)."""
    require_draft(quote)
    wanted = list(dict.fromkeys(int(i) for i in defect_ids))
    by_pk = {d.pk: d for d in Defect.objects.filter(pk__in=wanted).select_related("asset", "location", "round")}
    found = [by_pk[i] for i in wanted if i in by_pk]  # the quote keeps the order it was given (the customer rows follow it)
    for d in found:
        why = why_not_addable(quote, d)
        if why:
            raise QuoteError(f"Defect {d.pk} cannot be added: {why}")
    for d in found:
        QuoteDefect.objects.create(quote=quote, defect=d)
    return len(found)


@transaction.atomic
def remove_defect(quote: Quote, defect_id: int):
    """Take a defect and its lines off a draft quote."""
    require_draft(quote)
    quote.lines.filter(defect_id=defect_id).delete()
    QuoteDefect.objects.filter(quote=quote, defect_id=defect_id).delete()


def update_header(quote: Quote, *, client_ref: str, notes: str):
    require_draft(quote)
    quote.client_ref = client_ref.strip()[:100]
    quote.notes = notes.strip()
    quote.save()


def _defect_on_quote(quote: Quote, defect_id):
    if not defect_id:
        return None
    if not QuoteDefect.objects.filter(quote=quote, defect_id=defect_id).exists():
        raise QuoteError("That defect is not on this quote.")
    return defect_id


def _positive(value, label) -> Decimal:
    try:
        number = Decimal(str(value).strip())
    except Exception:
        raise QuoteError(f"{label} must be a number.")
    if not number.is_finite() or number <= 0:
        raise QuoteError(f"{label} must be more than zero.")
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def _not_negative(value, label) -> Decimal:
    try:
        number = Decimal(str(value).strip())
    except Exception:
        raise QuoteError(f"{label} must be a number.")
    if not number.is_finite() or number < 0:
        raise QuoteError(f"{label} cannot be negative.")
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def price_remedial(contract_id: int, rate_line_id: int, qty: Decimal) -> dict:
    rate = pricing.get_remedial_rate_line(contract_id, rate_line_id)
    if rate is None:
        raise QuoteError("Choose a remedial rate line of this contract.")
    label = rate["description"] or rate["class_name"] + (f" ({rate['variant']})" if rate["variant"] else "")
    return {"unit_price": rate["unit_price"], "line_total": money(rate["unit_price"] * qty), "description": label[:300],
            "rate_line_id": rate_line_id}


def price_labour(contract_id: int, role_id: int, work_type_id: int, hours: Decimal) -> dict:
    try:
        found = pricing.labour_rate(contract_id=contract_id, role_id=role_id, work_type_id=work_type_id)
    except Exception:
        raise QuoteError("Choose a labour role and a work type.")
    billed = max(hours, found["min_charge_hours"])
    return {"unit_price": found["rate"], "billed_hours": billed, "rate_rule": found["rule"],
            "line_total": money(found["rate"] * billed)}


def price_part(contract: Contract, cost: Decimal, qty: Decimal) -> dict:
    markup = contract.parts_markup_pct
    unit = money(cost * (1 + markup / 100))
    return {"cost": cost, "markup_pct": markup, "unit_price": unit, "line_total": money(cost * (1 + markup / 100) * qty)}


def price_hire(contract: Contract, cost: Decimal, qty: Decimal) -> dict:
    """Equipment or plant hire: cost x qty; the parts markup applies only when the contract says so (markup_on_hire)."""
    markup = contract.parts_markup_pct if contract.markup_on_hire else Decimal("0")
    unit = money(cost * (1 + markup / 100))
    return {"cost": cost, "markup_pct": markup, "unit_price": unit, "line_total": money(cost * (1 + markup / 100) * qty)}


def set_when_completed(quote: Quote, defect_id, text: str):
    require_draft(quote)
    if not quote.quote_defects.filter(defect_id=defect_id).update(when_completed=(text or "").strip()[:200]):
        raise QuoteError("That defect is not on this quote.")


@transaction.atomic
def add_line(quote: Quote, kind: str, *, defect_id=None, qty="1", rate_line_id=None, role_id=None, work_type_id=None,
             hours=None, description="", cost=None) -> QuoteLine:
    require_draft(quote)
    defect_id = _defect_on_quote(quote, defect_id)
    line = QuoteLine(quote=quote, kind=kind, defect_id=defect_id)
    if kind == QuoteLine.Kind.REMEDIAL:
        line.qty = _positive(qty, "Quantity")
        priced = price_remedial(quote.contract_id, int(rate_line_id or 0), line.qty)
        line.rate_line_id = priced.pop("rate_line_id")
        for k, v in priced.items():
            setattr(line, k, v)
    elif kind == QuoteLine.Kind.LABOUR:
        line.qty = Decimal("1")
        line.hours = _positive(hours, "Hours")
        priced = price_labour(quote.contract_id, int(role_id or 0), int(work_type_id or 0), line.hours)
        line.labour_role_id, line.work_type_id = int(role_id), int(work_type_id)
        for k, v in priced.items():
            setattr(line, k, v)
        line.description = description.strip()[:300] or "Labour"
    elif kind == QuoteLine.Kind.PART:
        if not description.strip():
            raise QuoteError("A part needs a description.")
        line.qty = _positive(qty, "Quantity")
        line.description = description.strip()[:300]
        for k, v in price_part(quote.contract, _not_negative(cost, "Cost"), line.qty).items():
            setattr(line, k, v)
    elif kind == QuoteLine.Kind.HIRE:
        if not description.strip():
            raise QuoteError("A hire line needs a description.")
        line.qty = _positive(qty, "Quantity")
        line.description = description.strip()[:300]
        for k, v in price_hire(quote.contract, _not_negative(cost, "Cost"), line.qty).items():
            setattr(line, k, v)
    else:
        raise QuoteError("Choose a kind of line.")
    line.save()
    return line


def remove_line(quote: Quote, line_id: int):
    require_draft(quote)
    quote.lines.filter(pk=line_id).delete()


@transaction.atomic
def reprice(quote: Quote) -> list[tuple[QuoteLine, Decimal, Decimal]]:
    """Recalculate every line of a draft from today's rates; returns (line, old total, new total) for the changes.

    A line whose rate line or labour role has gone keeps its saved price."""
    require_draft(quote)
    changes = []
    for line in quote.lines.all():
        old = line.line_total
        try:
            if line.kind == QuoteLine.Kind.REMEDIAL and line.rate_line_id:
                priced = price_remedial(quote.contract_id, line.rate_line_id, line.qty)
                priced.pop("rate_line_id")
                priced.pop("description")  # the description was worded when the line was saved
            elif line.kind == QuoteLine.Kind.LABOUR and line.labour_role_id and line.work_type_id:
                priced = price_labour(quote.contract_id, line.labour_role_id, line.work_type_id, line.hours)
            elif line.kind == QuoteLine.Kind.PART and line.cost is not None:
                priced = price_part(quote.contract, line.cost, line.qty)
            elif line.kind == QuoteLine.Kind.HIRE and line.cost is not None:
                priced = price_hire(quote.contract, line.cost, line.qty)
            else:
                continue
        except QuoteError:
            continue
        for k, v in priced.items():
            setattr(line, k, v)
        line.save()
        if line.line_total != old:
            changes.append((line, old, line.line_total))
    return changes


# ---- status ----

def _free_defects(quote: Quote):
    """Reject or expiry: the quote's defects go back to open (unless another live quote holds them)."""
    for qd in quote.quote_defects.all():
        if live_quote_of(qd.defect_id, exclude_quote_id=quote.pk) is None:
            core_defects.set_status(qd.defect_id, D.OPEN, only_from=(D.QUOTED, D.APPROVED))


@transaction.atomic
def issue(quote: Quote, today: datetime.date | None = None):
    today = today or datetime.date.today()
    if quote.status != Quote.Status.DRAFT:
        raise QuoteError("Only a draft quote can be issued.")
    if quote.contract.require_client_ref and not quote.client_ref.strip():
        raise QuoteError("This contract needs the client's reference (WO or PO number) before a quote is issued.")
    if not quote.lines.exists():
        raise QuoteError("Add at least one line before issuing the quote.")
    for qd in quote.quote_defects.select_related("defect"):
        if qd.defect.status != D.OPEN:
            raise QuoteError(f"Defect {qd.defect_id} is no longer open; remove it from the quote.")
    quote.status = Quote.Status.ISSUED
    quote.issued_on = today
    quote.valid_until = today + datetime.timedelta(days=CompanyDetails.load().quote_validity_days)
    quote.save()
    for qd in quote.quote_defects.all():
        core_defects.set_status(qd.defect_id, D.QUOTED, only_from=(D.OPEN,))


@transaction.atomic
def approve(quote: Quote):
    expire_if_due(quote)
    if quote.status != Quote.Status.ISSUED:
        raise QuoteError("Only an issued quote can be approved." if quote.status != Quote.Status.EXPIRED
                         else "This quote has expired.")
    quote.status = Quote.Status.APPROVED
    quote.save()
    for qd in quote.quote_defects.all():
        core_defects.set_status(qd.defect_id, D.APPROVED, only_from=(D.QUOTED, D.OPEN))


@transaction.atomic
def reject(quote: Quote):
    expire_if_due(quote)
    if quote.status != Quote.Status.ISSUED:
        raise QuoteError("Only an issued quote can be rejected.")
    quote.status = Quote.Status.REJECTED
    quote.save()
    _free_defects(quote)


def expire_if_due(quote: Quote, today: datetime.date | None = None) -> bool:
    today = today or datetime.date.today()
    if quote.status == Quote.Status.ISSUED and quote.valid_until and quote.valid_until < today:
        with transaction.atomic():
            quote.status = Quote.Status.EXPIRED
            quote.save()
            _free_defects(quote)
        return True
    return False


def expire_due(today: datetime.date | None = None) -> int:
    """Expire every issued quote whose valid-until date has passed; returns how many."""
    today = today or datetime.date.today()
    count = 0
    for quote in Quote.objects.filter(status=Quote.Status.ISSUED, valid_until__lt=today).select_related("contract"):
        count += expire_if_due(quote, today)
    return count
