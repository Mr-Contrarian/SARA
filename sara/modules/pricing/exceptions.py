"""Pricing's exception provider for Return Review (stage 4 brief 3.2): a work order with no rate."""
from sara.core.models import AssetClass

from . import api


def unpriced(row: dict) -> list[dict]:
    """One finding per billable per-asset work order of the row with no service rate for its exact key."""
    name = AssetClass.objects.values_list("name", flat=True).get(pk=row["class_id"])
    variant = row["rate_variant"]
    suffix = f" ({variant})" if variant else ""
    found = []
    for wo in row["work_orders"]:
        if not wo["billable"] or wo["billing_mode"] != "per_asset":
            continue
        if api.find_rate(row["contract_id"], "service", row["class_id"], wo["frequency_id"], variant) is None:
            found.append({
                "kind": "unpriced", "message": f"no rate for {name} {wo['frequency_code']}{suffix}.",
                "column": "asset_class"})
    return found
