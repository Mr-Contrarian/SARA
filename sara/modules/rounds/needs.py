"""'Needs you' providers of the rounds module (stage 3a brief 3.3)."""
from django.db.models import F, Q
from django.urls import reverse

from sara.core.models import Round

from .models import WorkbookCopy


def _url(rnd):
    return reverse("rounds:round_detail", args=[rnd.pk])


def copies_out(user):
    if not user.has_perm("core.view_round"):
        return []
    live = ~Q(status=WorkbookCopy.Status.VOID)
    rounds = (
        Round.objects.filter(status=Round.Status.ISSUED, copies__status=WorkbookCopy.Status.ISSUED)
        .select_related("site")
        .distinct()
        .order_by(F("planned_end").asc(nulls_last=True), "site__code", "period_label")
    )
    items = []
    for rnd in rounds:
        k = rnd.copies.filter(status=WorkbookCopy.Status.ISSUED).count()
        n = rnd.copies.filter(live).count()
        label = f"{rnd.site.code} {rnd.period_label}: {k} of {n} copies not returned"
        if rnd.planned_end:
            label += f" (due {rnd.planned_end.isoformat()})"
        items.append({"kind": "due", "label": label, "url": _url(rnd)})
    return items


def not_allocated(user):
    if not user.has_perm("core.view_round"):
        return []
    rounds = (
        Round.objects.filter(status=Round.Status.PLANNED, copies__isnull=True)
        .select_related("site")
        .order_by("site__code", "period_label")
    )
    return [
        {"kind": "draft", "label": f"{r.site.code} {r.period_label} is not allocated yet", "url": _url(r)}
        for r in rounds
    ]
