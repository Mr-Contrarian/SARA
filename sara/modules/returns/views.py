"""Return Review screens (stage 3b-2 brief section 7)."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.views.decorators.http import require_POST

import sara.modules.rounds.api as rounds_api
from sara.core import screens
from sara.core.models import AuditEntry
from sara.core.roles import require_perm
from sara.core.templatetags.shell import badge

from . import api
from .models import Return, ReturnException, ReturnRow
from .screens import RETURN_LIST, RETURN_RECORD, register_all

register_all()

VIEW = "returns.view_return"
UPLOAD = "returns.add_return"
CHANGE = "returns.change_return"
TONES = {"staged": "attention", "approved": "done", "rejected": "neutral"}
ACTION_LABELS = {"accept": "Accept", "skip_row": "Skip row", "pick": "Use choice"}
HISTORY_LIMIT = 50


def _errors(exc):
    return exc.messages if hasattr(exc, "messages") else [str(exc)]


def _title(ret):
    rnd = ret.copy.round
    return f"{rnd.site.code} {rnd.period_label} copy {ret.copy.copy_number}"


@require_perm(VIEW)
def return_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    left = Count("exceptions", filter=Q(exceptions__resolution="", exceptions__row__skipped=False), distinct=True)
    returns = Return.objects.select_related("copy__round__site", "uploaded_by").annotate(n_left=left)
    if status in dict(Return.Status.choices):
        returns = returns.filter(status=status)
    if q:
        returns = returns.filter(
            Q(copy__round__site__code__icontains=q) | Q(copy__round__period_label__icontains=q)
            | Q(uploaded_by__username__icontains=q))
    rows = [{
        "round": f"{r.copy.round.site.code} {r.copy.round.period_label}",
        "site": r.copy.round.site.name,
        "copy": r.copy.copy_number,
        "uploaded_by": r.uploaded_by.get_username() if r.uploaded_by else "",
        "uploaded_at": timezone.localtime(r.uploaded_at).strftime("%Y-%m-%d %H:%M"),
        "exceptions_left": r.n_left if r.status == Return.Status.STAGED else "",
        "status": badge(r.get_status_display(), TONES.get(r.status, "neutral")),
        "url": reverse("returns:return_detail", args=[r.pk]),
    } for r in returns.order_by("-uploaded_at")]
    options = [("all", "All")] + list(Return.Status.choices)
    opts = format_html_join(
        "", '<option value="{}"{}>{}</option>',
        ((v, " selected" if v == status else "", label) for v, label in options))
    filters = format_html(
        '<form method="get" class="filter-form"><label>Search <input type="search" name="q" value="{}"></label> '
        '<label>Status <select name="status">{}</select></label> <button type="submit" class="btn">Filter</button></form>',
        q, opts)
    actions = []
    if request.user.has_perm(UPLOAD):
        actions = [{"label": "Upload return", "url": reverse("returns:upload"), "method": "get", "primary": True}]
    return screens.render_list(
        request, RETURN_LIST, rows, filters_html=filters, actions=actions, empty="No returns match.",
        crumbs=[("Home", "/")])


@require_perm(UPLOAD)
def upload(request):
    errors = []
    chosen = ""
    if request.method == "POST":
        chosen = request.POST.get("copy", "")
        f = request.FILES.get("file")
        if not chosen.isdigit() or int(chosen) not in {c["id"] for c in rounds_api.open_copies()}:
            errors = ["Choose the copy this workbook belongs to."]
        elif f is None:
            errors = ["Choose the workbook file to upload."]
        else:
            try:
                ret = api.stage_return(int(chosen), f.read(), request.user, file_name=f.name)
                return redirect("returns:return_detail", return_id=ret)
            except ValidationError as exc:
                errors = _errors(exc)
    return render(request, "returns/upload.html", {
        "copies": rounds_api.open_copies(), "chosen": chosen, "errors": errors,
        "crumbs": [("Home", "/"), ("Returns", reverse("returns:return_list"))], "crumb_here": "Upload return",
    })


def _history(ret):
    entries = AuditEntry.objects.filter(
        Q(model="returns.Return", object_id=str(ret.pk)) | Q(model="rounds.WorkbookCopy", object_id=str(ret.copy_id))
    ).select_related("user").order_by("-at", "-id")[:HISTORY_LIMIT]
    return [{
        "time": timezone.localtime(e.at).strftime("%Y-%m-%d %H:%M"),
        "user": e.user.get_username() if e.user else "system",
        "action": e.get_action_display(), "model": e.model,
    } for e in entries]


PREVIEW_CUT = 80


def preview_lines(p: dict):
    """(the muted summary line, [{label, text, full}] for Defect, Comments and Severity), cut at 80 characters."""
    ref = p["asset_ref"] + (f" ({p['site_ref']})" if p["site_ref"] else "") if p["asset_ref"] else (
        f"({p['site_ref']})" if p["site_ref"] else "")
    line = " · ".join(x for x in (ref, p["asset_class"], p["location"], p["result"]) if x)
    extra = [{"label": label, "full": p[key],
              "text": p[key] if len(p[key]) <= PREVIEW_CUT else p[key][:PREVIEW_CUT] + "..."}
             for label, key in (("Defect", "defect_description"), ("Comments", "tech_notes"),
                                ("Severity", "defect_severity")) if p[key]]
    return line, extra


@require_perm(VIEW)
def return_detail(request, return_id):
    ret = get_object_or_404(Return.objects.select_related("copy__round__site", "uploaded_by"), pk=return_id)
    if ret.status == Return.Status.STAGED and request.user.has_perm(CHANGE):
        api.refresh_if_stale(ret.pk, request.user)  # stale rows of retired kinds or wording go quietly
    data = api.review(ret.pk) if ret.status == Return.Status.STAGED else None
    if data is None:
        data = {"summary": {}, "exceptions": [], "new_assets": [], "changes": [], "results": [], "defects": [],
                "removals": [], "not_reported": []}
    can_change = request.user.has_perm(CHANGE) and ret.status == Return.Status.STAGED
    similar = api.similar_counts(ret.pk) if can_change else {}
    fixes = api.fix_inputs(ret.pk) if can_change else {}
    no_access_n = api.no_access_counts(ret.pk) if can_change else {}
    for e in data["exceptions"]:
        e["preview_line"], e["preview_extra"] = preview_lines(e["preview"])
        e["fix"] = fixes.get(e["id"], [])
        e["no_access"] = e["id"] in no_access_n
        e["no_access_similar"] = no_access_n.get(e["id"], 0)
        e["buttons"] = [{"action": a, "label": ACTION_LABELS[a]} for a in e["actions"] if a != "pick"]
        e["choices"] = api.pick_choices(e["id"]) if "pick" in e["actions"] else []
        e["similar"] = similar.get(e["id"], 0) if not e["resolution"] else 0
    routine = sum(api.routine_open(ret.pk).values()) if can_change else 0
    context = {"ret": ret, "data": data, "can_change": can_change, "history": _history(ret),
               "corrections": [{**c, "time": timezone.localtime(c["at"]).strftime("%Y-%m-%d %H:%M")}
                               for c in api.row_history(ret.pk, HISTORY_LIMIT)],
               "staged": ret.status == Return.Status.STAGED, "routine": routine,
               "marked_name": api.sent_back_name(ret) if ret.sent_back_file else ""}
    actions = []
    if can_change:
        actions = [
            {"label": "Approve", "url": reverse("returns:approve", args=[ret.pk]), "method": "post", "primary": True},
            *([] if ret.source == Return.Source.COMPLETED else [
                {"label": "Send back to technician", "url": reverse("returns:send_back", args=[ret.pk]),
                 "method": "get", "primary": False}]),
            {"label": "Reject", "url": reverse("returns:reject", args=[ret.pk]), "method": "get", "primary": False},
        ]
    if ret.sent_back_file:
        actions.append({"label": "Download the marked workbook", "url": reverse("returns:download_marked", args=[ret.pk]),
                        "method": "get", "primary": False})
    return screens.render_record(
        request, RETURN_RECORD, context, _title(ret),
        badge={"label": ret.get_status_display(), "tone": TONES.get(ret.status, "neutral")},
        actions=actions, crumbs=[("Home", "/"), ("Returns", reverse("returns:return_list"))])


@require_perm(CHANGE)
@require_POST
def resolve(request, exception_id):
    exc = get_object_or_404(ReturnException, pk=exception_id)
    picked = request.POST.get("picked_id", "")
    try:
        n = api.resolve(exc.pk, request.POST.get("action", ""), request.user, int(picked) if picked.isdigit() else None,
                        apply_to_similar=request.POST.get("apply_to_similar") == "1")
        if n > 1:
            messages.success(request, f"{n} exceptions resolved.")
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect(reverse("returns:return_detail", args=[exc.return_ref_id]) + "#panel-exceptions")


def _row_of(return_id, row_id):
    return get_object_or_404(ReturnRow, pk=row_id, return_ref_id=return_id)


def _similar_of(request):
    """The exception id of an `Also apply to n like this` tick (its value), or None."""
    raw = request.POST.get("apply_to_similar_of", "")
    return int(raw) if request.POST.get("apply_to_similar") == "1" and raw.isdigit() else None


@require_perm(CHANGE)
@require_POST
def correct(request, return_id, row_id):
    row = _row_of(return_id, row_id)
    values = {k[2:]: v for k, v in request.POST.items() if k.startswith("v_") and v.strip()}
    try:
        if not values:
            raise ValidationError("Give a value to save.")
        n = api.correct_row(row.pk, values, request.user, apply_to_similar_of=_similar_of(request))
        messages.success(request, f"Saved: {n} row(s) changed.")
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect(reverse("returns:return_detail", args=[return_id]) + "#panel-exceptions")


@require_perm(CHANGE)
@require_POST
def no_access(request, return_id, row_id):
    row = _row_of(return_id, row_id)
    try:
        n = api.mark_no_access(row.pk, request.user, apply_to_similar_of=_similar_of(request))
        messages.success(request, f"Changed to no access: {n} row(s).")
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect(reverse("returns:return_detail", args=[return_id]) + "#panel-exceptions")


@require_perm(CHANGE)
@require_POST
def recheck(request, return_id):
    ret = get_object_or_404(Return, pk=return_id)
    try:
        left = api.recheck(ret.pk, request.user)
        messages.success(request, f"Checked again: {left} exceptions left.")
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect(reverse("returns:return_detail", args=[ret.pk]) + "#panel-exceptions")


ROUTINE_LABELS = {
    "read_only_changed": "read-only change", "new_location": "new location", "unknown_initials": "unknown initials",
    "child_elsewhere": "child elsewhere", "no_result": "no result",
}


def _routine_text(counts):
    return ", ".join(f"{n} {ROUTINE_LABELS[k]}" for k, n in counts.items())


@require_perm(CHANGE)
def accept_routine(request, return_id):
    ret = get_object_or_404(Return.objects.select_related("copy__round__site"), pk=return_id)
    if request.method != "POST":
        counts = api.routine_open(ret.pk)
        return render(request, "returns/accept_routine.html", {
            "ret": ret, "title": _title(ret), "counts": [(ROUTINE_LABELS[k], n) for k, n in counts.items()],
            "total": sum(counts.values()), "crumb_here": "Accept routine exceptions",
            "crumbs": [("Home", "/"), ("Returns", reverse("returns:return_list")),
                       (_title(ret), reverse("returns:return_detail", args=[ret.pk]))]})
    try:
        counts = api.accept_routine(ret.pk, request.user)
        messages.success(request, f"Accepted {sum(counts.values())} routine exceptions"
                         + (f" ({_routine_text(counts)})." if counts else "."))
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect(reverse("returns:return_detail", args=[ret.pk]) + "#panel-exceptions")


@require_perm(CHANGE)
def send_back(request, return_id):
    ret = get_object_or_404(Return.objects.select_related("copy__round__site"), pk=return_id)
    if request.method != "POST":
        n = api.open_marked_count(ret.pk) if ret.status == Return.Status.STAGED else 0
        return render(request, "returns/send_back.html", {
            "ret": ret, "title": _title(ret), "n": n, "crumb_here": "Send back to technician",
            "crumbs": [("Home", "/"), ("Returns", reverse("returns:return_list")),
                       (_title(ret), reverse("returns:return_detail", args=[ret.pk]))]})
    try:
        api.send_back(ret.pk, request.user)
        messages.success(request, "Return sent back. The copy is issued again; download the marked workbook below.")
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect("returns:return_detail", return_id=ret.pk)


@require_perm(VIEW)
def download_marked(request, return_id):
    ret = get_object_or_404(Return, pk=return_id)
    if not ret.sent_back_file:
        raise Http404("This return was not sent back.")
    return FileResponse(ret.sent_back_file.open("rb"), as_attachment=True, filename=api.sent_back_name(ret))


@require_perm(CHANGE)
@require_POST
def approve(request, return_id):
    try:
        counts = api.approve(return_id, request.user)
        messages.success(
            request, f"Approved: {counts['results']} results, {counts['new_assets']} new assets, "
                     f"{counts['defects']} defects.")
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect("returns:return_detail", return_id=return_id)


@require_perm(CHANGE)
def reject(request, return_id):
    if request.method != "POST":
        ret = get_object_or_404(Return.objects.select_related("copy__round__site"), pk=return_id)
        return render(request, "returns/reject.html", {
            "ret": ret, "title": _title(ret), "crumb_here": "Reject",
            "crumbs": [("Home", "/"), ("Returns", reverse("returns:return_list")),
                       (_title(ret), reverse("returns:return_detail", args=[ret.pk]))]})
    try:
        api.reject(return_id, request.user)
        messages.success(request, "Return rejected. The copy is issued again.")
    except ValidationError as err:
        for m in _errors(err):
            messages.error(request, m)
    return redirect("returns:return_detail", return_id=return_id)
