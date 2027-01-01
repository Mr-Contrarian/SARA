"""Public interface of Quote Builder (stage 4 fills this in)."""
from __future__ import annotations

from .models import Quote


def quote_statuses() -> list[str]:
    """Quote statuses of spec 8c.4."""
    return [value for value, _ in Quote.Status.choices]


def delete_contract_quotes(contract_id: int) -> int:
    """Delete a contract's quotes and their lines (lines first); returns the quotes removed."""
    from .models import QuoteLine

    QuoteLine.objects.filter(quote__contract_id=contract_id).delete()
    count, _ = Quote.objects.filter(contract_id=contract_id).delete()
    return count


def defect_quotes(defect_ids) -> dict[int, tuple[str, str]]:
    """{defect id: (quote number, quote status label)} for defects on a draft, issued or approved quote.

    A defect on a rejected or expired quote is not listed (it is open again)."""
    from .models import QuoteDefect

    live = (Quote.Status.DRAFT, Quote.Status.ISSUED, Quote.Status.APPROVED)
    out = {}
    for qd in (QuoteDefect.objects.filter(defect_id__in=list(defect_ids), quote__status__in=live)
               .select_related("quote").order_by("id")):
        out[qd.defect_id] = (qd.quote.number, qd.quote.get_status_display())
    return out
