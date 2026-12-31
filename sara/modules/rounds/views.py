"""Round screens (stage 2 brief section 5, rebuilt in the shell by stage 3a brief section 7)."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.views.decorators.http import require_POST

from sara.core import screens
from sara.core.models import Asset, AuditEntry, Round
from sara.core.roles import require_perm
from sara.core.templatetags.shell import COPY_TONES, ROUND_TONES, badge

import sara.modules.work_order_rules.api as rules_api

from . import api
from .models import CopyAsset, WorkbookCopy
from .screens import ROUND_LIST, ROUND_RECORD, register_all

register_all()

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ALLOCATE_CHOICES = [("all", "All assets"), ("subsystem", "Subsystem"), ("level1", "Level 1 (top location)"), ("assets", "Asset refs")]
MAX_COPIES = 50
OPEN_STATUSES = ["planned", "issued", "returned", "approved"]
LIFECYCLE = [(value, label) for value, label in Round.Status.choices]
HISTORY_LIMIT = 50

VIEW = "core.view_round"
CHANGE = "rounds.change_workbookcopy"


def _errors(exc):
    return exc.messages if hasattr(exc, "messages") else [str(exc)]


def _filters_html(q, status):
    options = [("open", "Open"), ("all", "All")] + list(Round.Status.choices)
    opts = format_html_join(
        "", '<option value="{}"{}>{}</option>',
        ((v, " selected" if v == status else "", label) for v, label in options),
    )
    return format_html(
        '<form method="get" class="filter-form"><label>Search <input type="search" name="q" value="{}"></label> '
        '<label>Status <select name="status">{}</select></label> <button type="submit" class="btn">Filter</button></form>',
        q, opts,
    )


@require_perm(VIEW)
def round_list(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "open")
    live = ~Q(copies__status=WorkbookCopy.Status.VOID)
    rounds = (
        Round.objects.select_related("site__client", "contract")
        .prefetch_related("frequencies")
        .annotate(
            n_copies=Count("copies", filter=live, distinct=True),
            n_assets=Count("copies__copy_assets__asset", filter=live, distinct=True),
        )
        .order_by("site__code", "period_label")
    )
    if status == "open":
        rounds = rounds.filter(status__in=OPEN_STATUSES)
    elif status != "all" and status in dict(Round.Status.choices):
        rounds = rounds.filter(status=status)
    if q:
        rounds = rounds.filter(
            Q(site__code__icontains=q) | Q(site__name__icontains=q) | Q(period_label__icontains=q)
            | Q(site__client__name__icontains=q) | Q(contract__name__icontains=q)
            | Q(contract__number__icontains=q)
        )
    rows = [{
        "round": str(r),
        "site": r.site.name,
        "client": r.site.client.name,
        "contract": r.contract.name,
        "frequencies": ", ".join(f.code for f in sorted(r.frequencies.all(), key=lambda f: f.months)),
        "copies": r.n_copies,
        "assets": r.n_assets,
        "due": r.planned_end.isoformat() if r.planned_end else "",
        "status": badge(r.get_status_display(), ROUND_TONES.get(r.status, "neutral")),
        "url": reverse("rounds:round_detail", args=[r.pk]),
    } for r in rounds]
    return screens.render_list(
        request, ROUND_LIST, rows, filters_html=_filters_html(q, status), empty="No rounds match.",
        crumbs=[("Home", "/")],
    )


def covers_text(copy, level1_name):
    """What a copy covers (brief 7.3)."""
    alloc = copy.allocation or {}
    by, values = alloc.get("by", "all"), alloc.get("values", [])
    if by == "subsystem":
        return "Subsystem: " + ", ".join(values)
    if by == "level1":
        return f"{level1_name}: " + ", ".join(values)
    if by == "assets":
        return f"{len(values)} asset ref(s)"
    return "All assets"


def split_text(copies, level1_name):
    """How the round's copies are split (brief 7.3); empty with no copies."""
    kinds = {(c.allocation or {}).get("by", "all") for c in copies}
    if not kinds:
        return ""
    if len(kinds) > 1:
        return "Mixed"
    return {"all": "All assets", "subsystem": "Subsystem", "level1": level1_name, "assets": "Asset refs"}.get(
        kinds.pop(), "All assets"
    )


def _history(rnd, copy_ids):
    entries = AuditEntry.objects.filter(
        Q(model="core.Round", object_id=str(rnd.pk))
        | Q(model="rounds.WorkbookCopy", object_id__in=[str(i) for i in copy_ids])
    ).select_related("user").order_by("-at", "-id")[:HISTORY_LIMIT]
    return [{
        "time": timezone.localtime(e.at).strftime("%Y-%m-%d %H:%M"),
        "user": e.user.get_username() if e.user else "system",
        "action": e.get_action_display(),
        "model": e.model,
    } for e in entries]


@require_perm(VIEW)
def round_detail(request, round_id):
    rnd = get_object_or_404(Round.objects.select_related("site__client", "contract"), pk=round_id)
    level1 = rnd.site.level1_name
    all_copies = list(rnd.copies.annotate(n_assets=Count("copy_assets")).prefetch_related("technicians"))
    copies = [{
        "obj": c,
        "technicians": ", ".join(sorted(t.initials for t in c.technicians.all())),
        "covers": covers_text(c, level1),
        "generated": bool(c.file),
        "tone": COPY_TONES.get(c.status, "neutral"),
    } for c in all_copies]
    live = [c for c in all_copies if c.status != WorkbookCopy.Status.VOID]
    allocated = CopyAsset.objects.filter(copy__in=live).values_list("asset_id", flat=True)
    unallocated = Asset.objects.filter(site=rnd.site, status=Asset.Status.ACTIVE).exclude(pk__in=allocated).count()
    order = [v for v, _ in LIFECYCLE]
    here = order.index(rnd.status)
    lifecycle = [
        {"label": label, "state": "done" if i < here else "now" if i == here else ""}
        for i, (_, label) in enumerate(LIFECYCLE)
    ]
    context = {
        "round": rnd,
        "frequencies": ", ".join(f.code for f in rnd.frequencies.order_by("months")),
        "lifecycle": lifecycle,
        "copies": copies,
        "split": split_text(live, level1),
        "unallocated": unallocated,
        "numbers": rules_api.round_number_rows(rnd.pk),
        "numbers_locked": api.numbers_locked(rnd.pk),
        "can_edit_numbers": request.user.has_perm(CHANGE),
        "history": _history(rnd, [c.pk for c in all_copies]),
    }
    actions = []
    if request.user.has_perm(CHANGE):
        actions = [
            {"label": "Allocate", "url": reverse("rounds:allocate", args=[rnd.pk]), "method": "get", "primary": False},
            {"label": "Generate workbooks", "url": reverse("rounds:generate", args=[rnd.pk]), "method": "post", "primary": True},
        ]
    if request.user.has_perm("completed_import.change_completedmapping"):  # by name: rounds never imports completed_import
        actions += [
            {"label": "Import numbers", "url": reverse("completed_import:numbers", args=[rnd.pk]), "method": "get", "primary": False},
            {"label": "Import a completed workbook", "url": reverse("completed_import:completed", args=[rnd.pk]),
             "method": "get", "primary": False},
        ]
    title = str(rnd)
    return screens.render_record(
        request, ROUND_RECORD, context, title,
        badge={"label": rnd.get_status_display(), "tone": ROUND_TONES.get(rnd.status, "neutral")},
        actions=actions, crumbs=[("Home", "/"), ("Rounds", reverse("rounds:round_list"))],
    )


def _form_rows(count, data=None, existing=None):
    rows = []
    for i in range(1, count + 1):
        if data is not None:
            rows.append({
                "n": i,
                "technicians": data.get(f"copy-{i}-technicians", ""),
                "by": data.get(f"copy-{i}-by", "all"),
                "values": data.get(f"copy-{i}-values", ""),
            })
        else:
            c = existing[i - 1] if existing and i <= len(existing) else None
            rows.append({
                "n": i,
                "technicians": ", ".join(sorted(t.initials for t in c.technicians.all())) if c else "",
                "by": (c.allocation or {}).get("by", "all") if c else "all",
                "values": ", ".join((c.allocation or {}).get("values", [])) if c else "",
            })
    return rows


@require_perm(CHANGE)
def allocate(request, round_id):
    rnd = get_object_or_404(Round.objects.select_related("site"), pk=round_id)
    errors = []
    if request.method == "POST":
        try:
            count = int(request.POST.get("copies", ""))
            if not 1 <= count <= MAX_COPIES:
                raise ValueError
        except ValueError:
            count = 1
            errors.append(f"Number of copies must be a whole number from 1 to {MAX_COPIES}.")
        rows = _form_rows(count, data=request.POST)
        if not errors:
            specs = [{
                "technicians": [t for t in (x.strip() for x in r["technicians"].split(",")) if t],
                "by": r["by"],
                "values": [v for v in (x.strip() for x in r["values"].split(",")) if v],
            } for r in rows]
            try:
                api.allocate(rnd.pk, specs)
                return redirect("rounds:round_detail", round_id=rnd.pk)
            except ValidationError as exc:
                errors = _errors(exc)
    else:
        existing = list(rnd.copies.prefetch_related("technicians"))
        try:
            count = int(request.GET.get("copies") or len(existing) or 1)
        except ValueError:
            count = 1
        count = min(max(count, 1), MAX_COPIES)
        rows = _form_rows(count, existing=existing)
        if rnd.status != Round.Status.PLANNED:
            errors = [f"Round is already issued (status: {rnd.status}); copies can no longer change."]
    title = str(rnd)
    return render(request, "rounds/allocate.html", {
        "round": rnd, "rows": rows, "count": len(rows), "errors": errors, "choices": ALLOCATE_CHOICES,
        "crumbs": [("Home", "/"), ("Rounds", reverse("rounds:round_list")),
                   (title, reverse("rounds:round_detail", args=[rnd.pk]))],
        "crumb_here": "Allocate",
    })


@require_perm(CHANGE)
def numbers(request, round_id):
    rnd = get_object_or_404(Round.objects.select_related("site"), pk=round_id)
    errors = []
    locked = api.numbers_locked(rnd.pk)
    if locked:
        errors = [rules_api.LOCKED_MESSAGE]
    elif request.method == "POST":
        rows = rules_api.round_number_rows(rnd.pk)
        posted = {r["rule_id"]: {"client_wo": request.POST.get(f"client-{r['rule_id']}", r["client_wo"]),
                                 "contractor_wo": request.POST.get(f"contractor-{r['rule_id']}", r["contractor_wo"])}
                  for r in rows}
        try:
            changed = rules_api.set_round_numbers(rnd.pk, posted, request.user)
            messages.success(request, f"Saved {changed} change(s).")
            return redirect("rounds:round_detail", round_id=rnd.pk)
        except ValidationError as exc:
            errors = _errors(exc)
    title = str(rnd)
    return render(request, "rounds/numbers.html", {
        "round": rnd, "numbers": rules_api.round_number_rows(rnd.pk), "errors": errors, "locked": locked,
        "crumbs": [("Home", "/"), ("Rounds", reverse("rounds:round_list")),
                   (title, reverse("rounds:round_detail", args=[rnd.pk]))],
        "crumb_here": "Work order numbers",
    })


@require_perm(CHANGE)
@require_POST
def generate(request, round_id):
    rnd = get_object_or_404(Round, pk=round_id)
    done = 0
    for copy in rnd.copies.exclude(status__in=[WorkbookCopy.Status.IMPORTED, WorkbookCopy.Status.VOID]):
        try:
            api.generate(copy.pk)
            done += 1
        except ValidationError as exc:
            for msg in _errors(exc):
                messages.error(request, f"Copy {copy.copy_number}: {msg}")
    if done:
        messages.success(request, f"Generated {done} workbook(s).")
    elif not rnd.copies.exists():
        messages.error(request, "There are no copies to generate: allocate the assets first.")
    return redirect("rounds:round_detail", round_id=rnd.pk)


@require_perm(VIEW)
def download(request, copy_id):
    copy = get_object_or_404(WorkbookCopy.objects.select_related("round__site"), pk=copy_id)
    if not copy.file:
        raise Http404("This copy has not been generated.")
    return FileResponse(copy.file.open("rb"), as_attachment=True, filename=api.file_name(copy), content_type=XLSX)
