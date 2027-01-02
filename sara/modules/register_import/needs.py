"""'Needs you' provider of the register import: held rows waiting for assignment (stage 4a11 A3, the Home tile)."""
from django.db.models import Count
from django.urls import reverse

from .models import HeldRow


def waiting(user):
    if not user.has_perm("register_import.change_importrun"):
        return []
    sites = (HeldRow.objects.filter(state=HeldRow.State.HELD).values("run__site_id", "run__site__code")
             .annotate(n=Count("pk")).order_by("run__site__code"))
    return [{
        "kind": "held",
        "label": f"{s['run__site__code']}: {s['n']} imported row(s) held for assignment",
        "url": reverse("register_import:outstanding") + f"?site={s['run__site_id']}",
    } for s in sites]
