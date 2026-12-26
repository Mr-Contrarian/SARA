"""'Needs you' provider of the returns module (stage 3b-2 brief 7.4)."""
from django.urls import reverse

from .models import Return


def waiting(user):
    if not user.has_perm("returns.view_return"):
        return []
    items = []
    for ret in Return.objects.filter(status=Return.Status.STAGED).select_related("copy__round__site").order_by("uploaded_at"):
        left = ret.exceptions.filter(resolution="", row__skipped=False).count()
        rnd = ret.copy.round
        items.append({
            "kind": "review",
            "label": f"{rnd.site.code} {rnd.period_label} copy {ret.copy.copy_number}: "
                     f"return waiting for review ({left} exceptions left)",
            "url": reverse("returns:return_detail", args=[ret.pk]),
        })
    return items
