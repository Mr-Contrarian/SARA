"""The defect record and its lifecycle actions (stage 4a9 B2): mark rectified, reopen, close with a reason."""
from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from . import defects
from .models import AuditEntry, Defect
from .roles import require_perm


def _date(text):
    from datetime import date

    try:
        return date.fromisoformat((text or "").strip()) if (text or "").strip() else None
    except ValueError:
        return None


@require_perm("core.view_asset")
def defect_record(request, pk):
    d = get_object_or_404(Defect.objects.select_related("asset__site", "location", "severity", "round", "closed_by",
                                                        "rectified_by", "closed_by_round"), pk=pk)
    history = AuditEntry.objects.filter(model="core.Defect", object_id=str(d.pk)).select_related("user")[:30]
    history = list(history)
    for h in history:  # the audit row holds the stored value ('quoted'); the page shows its label ('Quoted')
        status = (h.after or {}).get("status")
        h.status_label = Defect.Status(status).label if status in Defect.Status.values else ""
    crumbs = [("Home", "/")] + ([(d.asset.asset_ref, reverse("asset_record", args=[d.asset_id]))] if d.asset_id else [])
    return render(request, "sara/defect_record.html", {
        "d": d, "history": history, "crumbs": crumbs, "crumb_here": d.number, "title": f"Defect {d.number}",
        "can_change": request.user.has_perm("core.change_defect")})


@require_perm("core.change_defect")
def defect_action(request, pk, action):
    if request.method != "POST":
        raise Http404
    d = get_object_or_404(Defect, pk=pk)
    post = request.POST
    try:
        if action == "rectify":
            on = _date(post.get("on"))
            if post.get("on", "").strip() and on is None:
                raise defects.DefectError("Enter the date as year-month-day.")
            defects.mark_rectified(d, request.user, on=on, note=post.get("note", ""))
            messages.success(request, f"{d.number} marked rectified.")
        elif action == "reopen":
            defects.reopen(d, request.user, reason=post.get("reason", ""))
            messages.success(request, f"{d.number} reopened.")
        elif action == "close":
            defects.close(d, request.user, reason=post.get("reason", ""))
            messages.success(request, f"{d.number} closed.")
        else:
            raise Http404
    except defects.DefectError as e:
        messages.error(request, str(e))
    back = post.get("next", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}):
        return HttpResponseRedirect(back)
    return redirect("defect_record", pk=pk)


@require_perm("core.change_defect")
def defects_rectify(request):
    """Mark the ticked defects rectified (the Defect Report's tick boxes)."""
    if request.method != "POST":
        raise Http404
    ids = [int(x) for x in request.POST.getlist("defect") if x.isdigit()]
    if not ids:
        messages.error(request, "Tick at least one defect.")
    else:
        on = _date(request.POST.get("on"))
        marked, skipped = defects.mark_rectified_many(ids, request.user, on=on, note=request.POST.get("note", ""))
        if marked:
            messages.success(request, f"{len(marked)} defect(s) marked rectified.")
        for s in skipped:
            messages.error(request, s)
    back = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}) or not back:
        back = "/"
    return HttpResponseRedirect(back)
