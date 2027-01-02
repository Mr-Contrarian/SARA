"""One helper for wall-clock limits in tests (4a11 D1).

Slow shared CI runners miss tight limits, so every time limit is scaled by SARA_TEST_TIME_FACTOR (default 1; the
CI workflow sets 3). Query-count assertions are never scaled: keep them strict.
"""
import os


def factor() -> float:
    try:
        return max(float(os.environ.get("SARA_TEST_TIME_FACTOR", "1")), 1.0)
    except ValueError:
        return 1.0


def limit(seconds: float) -> float:
    """The limit in seconds for this machine: `assert took < limit(5)`."""
    return seconds * factor()
