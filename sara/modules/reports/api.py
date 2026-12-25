"""Public interface of Reports (stage 4 fills this in). Reports own no tables."""
from __future__ import annotations

from sara.core import registry


def report_providers() -> list:
    """Report providers registered by the installed modules."""
    return registry.report_providers()
