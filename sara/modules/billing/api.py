"""Public interface of Billing (stage 4 brief 4.7)."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from sara.core.models import Round

from . import lines as _lines
from .models import BillingLine

CENT = Decimal("0.01")


def _line_dict(line: BillingLine) -> dict:
    return {
        "id": line.pk, "kind": line.kind, "round_id": line.round_id, "result_id": line.result_id,
        "frequency_id": line.frequency_id, "rule_id": line.work_order_rule_id, "rate_line_id": line.rate_line_id,
        "contract_number": line.contract_number, "client_wo": line.client_wo, "contractor_wo": line.contractor_wo,
        "asset_ref": line.asset_ref, "class_name": line.class_name,
        "subsystem_name": line.subsystem_name, "sor_code": line.sor_code, "rate_description": line.rate_description,
        "frequency_months": line.frequency.months, "client_group_code": line.client_group_code,
        "client_class_code": line.client_class_code, "client_asset_id": line.client_asset_id,
        "frequency_code": line.frequency_code, "rate_variant": line.rate_variant, "qty": line.qty,
        "unit_price": line.unit_price, "total": line.total, "exported_at": line.exported_at,
    }


def lines_for_round(round_id: int) -> list[dict]:
    """The round's billing lines as plain dicts, by client work order, then asset ref, then frequency."""
    lines = BillingLine.objects.filter(round_id=round_id).select_related("frequency")
    return [_line_dict(x) for x in sorted(
        lines, key=lambda x: (x.client_wo, x.kind == BillingLine.Kind.LUMP_SUM, x.asset_ref, x.frequency.months, x.pk))]


def gst_for(subtotal: Decimal, gst_setting: str) -> Decimal:
    """GST on a subtotal (brief 4.5, 13.9), rounded half up to the cent."""
    rate = Decimal(str(settings.SARA_GST_RATE))
    if gst_setting == "exclusive":
        gst = subtotal * rate
    elif gst_setting == "inclusive":
        gst = subtotal * rate / (1 + rate)
    else:
        gst = Decimal("0")
    return gst.quantize(CENT, rounding=ROUND_HALF_UP)


def round_totals(round_id: int) -> dict:
    """subtotal, gst, total, gst_setting, line_count for the round. Amounts are as priced; GST is computed once."""
    rnd = Round.objects.select_related("contract").get(pk=round_id)
    setting = rnd.contract.gst_setting
    agg = BillingLine.objects.filter(round_id=round_id).aggregate(s=Sum("total"))
    subtotal = (agg["s"] or Decimal("0")).quantize(CENT)
    gst = gst_for(subtotal, setting)
    total = subtotal + gst if setting == "exclusive" else subtotal
    return {
        "subtotal": subtotal, "gst": gst, "total": total, "gst_setting": setting,
        "line_count": BillingLine.objects.filter(round_id=round_id).count(),
    }


def mark_exported(round_id: int) -> int:
    """Stamp exported_at on the round's lines not yet exported; returns the number stamped."""
    return BillingLine.objects.filter(round_id=round_id, exported_at__isnull=True).update(exported_at=timezone.now())


def delete_site_lines(site_id: int) -> int:
    """Delete every billing line of a site's rounds (demo reset or a datafix). The delete trigger is not
    involved: the guard refuses UPDATE only."""
    count, _ = BillingLine.objects.filter(round__site_id=site_id).delete()
    return count


def unpriced_links(round_id: int) -> list[dict]:
    """Billable per-asset links of the round's approved Pass/Fail results with no billing line yet:
    {result_id, asset_ref, class_name, frequency_code, rate_variant, client_wo, reason}."""
    return _lines.unpriced_links(round_id)


def price_again(round_id: int, user=None) -> int:
    """Bill the unpriced links that now have a rate, once each; returns the number of lines written."""
    return _lines.price_again(round_id, user)
