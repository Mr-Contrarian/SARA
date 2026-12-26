"""Round screens (stage 2 brief, section 5): list, round page, allocate, generate, download."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from sara.core.models import Round

from . import api
from .models import WorkbookCopy

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ALLOCATE_CHOICES = [("all", "All assets"), ("subsystem", "Subsystem"), ("level1", "Level 1 (top location)"), ("assets", "Asset refs")]
MAX_COPIES = 50


def _errors(exc):
    return exc.messages if hasattr(exc, "messages") else [str(exc)]


@login_required
def round_list(request):
    rounds = Round.objects.select_related("site").order_by("site__code", "period_label")
    return render(request, "rounds/round_list.html", {"rounds": rounds})


@login_required
def round_detail(request, round_id):
    rnd = get_object_or_404(Round.objects.select_related("site"), pk=round_id)
    copies = []
    for c in rnd.copies.annotate(n_assets=Count("copy_assets")).prefetch_related("technicians"):
        copies.append({
            "obj": c,
            "technicians": ", ".join(sorted(t.initials for t in c.technicians.all())),
            "generated": bool(c.file),
        })
    return render(request, "rounds/round_detail.html", {
        "round": rnd,
        "frequencies": ", ".join(f.code for f in rnd.frequencies.order_by("months")),
        "copies": copies,
        "can_generate": any(c["obj"].status not in ("imported", "void") for c in copies),
    })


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


@login_required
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
    return render(request, "rounds/allocate.html", {
        "round": rnd, "rows": rows, "count": len(rows), "errors": errors, "choices": ALLOCATE_CHOICES,
    })


@login_required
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


@login_required
def download(request, copy_id):
    copy = get_object_or_404(WorkbookCopy.objects.select_related("round__site"), pk=copy_id)
    if not copy.file:
        raise Http404("This copy has not been generated.")
    return FileResponse(copy.file.open("rb"), as_attachment=True, filename=api.file_name(copy), content_type=XLSX)
