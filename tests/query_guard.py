"""Query-count guard (stage 4a10): a screen's query count must not grow with the number of rows it shows.

`assert_flat(client, url, grow, small, big)` grows the data to `small` rows' worth, counts the queries of one GET,
grows it to `big` (3 x small), counts again, and fails if the second count is higher (by more than `slack`).
`grow(n)` adds n more of everything the screen lists (assets, defects, results); the caller supplies it.
"""
from django.db import connection
from django.test.utils import CaptureQueriesContext


def count_queries(client, url: str) -> int:
    """How many queries one GET of `url` runs (the response must be 200)."""
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(url)
    assert response.status_code == 200, (url, response.status_code)
    return len(ctx)


def assert_flat(client, url: str, grow, small: int = 10, big: int | None = None, slack: int = 0) -> tuple[int, int]:
    """Grow to `small`, count; grow to `big` (default 3 x small), count; assert no growth. Returns both counts."""
    big = big or small * 3
    grow(small)
    count_queries(client, url)  # warm-up: first use creates defaults (a client's default report layouts), once
    few = count_queries(client, url)
    grow(big - small)
    many = count_queries(client, url)
    assert many <= few + slack, f"{url}: {few} queries for {small} rows, {many} for {big}"
    return few, many
