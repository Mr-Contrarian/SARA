"""Public interface of Reports. Reports own no tables; they read core models and other modules' api.py."""
from __future__ import annotations

from django.urls import reverse

import sara.modules.rounds.api as rounds_api
from sara.core import registry
from sara.core.models import Field


def report_providers() -> list:
    """Report providers registered by the installed modules."""
    return registry.report_providers()


def provider_available(provider) -> bool:
    needs = provider.get("needs", {})
    if any(k not in rounds_api.CORE_KEYS for k in needs.get("core", [])):
        return False
    return all(Field.objects.filter(role=r, active=True).exists() for r in needs.get("roles", []))


def available_providers(user=None) -> list:
    """Providers whose needs are met (every core column key exists, every field role has an active Field) and which
    the user may open; each with its url resolved."""
    out = []
    for p in report_providers():
        if not provider_available(p) or (user is not None and not user.has_perm(p["perm"])):
            continue
        out.append(dict(p, href=reverse(p["url"])))
    return out


def provider(key: str):
    """The provider with this key when its needs are met, else None (the page answers 404)."""
    for p in report_providers():
        if p["key"] == key and provider_available(p):
            return p
    return None


def defect_ids(site_id: int, **filters) -> list[int]:
    """Defect ids in the Defect Report's order; filters are the report's: contract_id, group_id, building, status
    (default "open,quoted,approved"; a comma list of statuses, "" for all), max_rank."""
    from . import data

    return data.defect_ids(site_id, **filters)
