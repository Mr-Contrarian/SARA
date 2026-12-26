"""Public interface of Return Review (stage 3 fills this in)."""
from __future__ import annotations

from .models import RoundResult


def result_values() -> list[str]:
    """The result values of spec 7.3, in dropdown order."""
    return [value for value, _ in RoundResult.Result.choices]


def delete_site_results(site_id: int) -> int:
    """Delete a site's results and returns, children first (nothing cascades into evidence, spec 5).

    For a demo reset or a datafix; returns the number of results removed.
    """
    from .models import Return

    count, _ = RoundResult.objects.filter(round__site_id=site_id).delete()
    Return.objects.filter(copy__round__site_id=site_id).delete()
    return count
