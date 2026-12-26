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
