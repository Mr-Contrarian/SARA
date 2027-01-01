"""The Import task lists screen (stage 4a5-2 brief 2): upload, map columns, resolve, preview, apply.

One form carries every choice, so each step posts everything again; nothing is written until Apply."""
from __future__ import annotations

from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from sara.core.models import AssetClass, Client, Frequency, Site
from sara.core.roles import require_perm

from . import tasklists as tl, upload

PERM = "class_library.add_tasklist"
CRUMBS = [("Home", "/")]


def _sites(client_id, ids):
    return list(Site.objects.filter(client_id=client_id, pk__in=[i for i in (upload.to_int(x) for x in ids) if i])
                .order_by("code"))


@require_perm(PERM)
@require_http_methods(["GET", "POST"])
def task_lists(request):
    token = request.GET.get("t", "")
    data, name = upload.load(request, token)
    if data is None:
        return _upload_page(request)
    src = request.POST if request.method == "POST" else request.GET
    client = Client.objects.filter(pk=upload.to_int(src.get("client"), 0)).first()
    sites = _sites(client.pk, src.getlist("site")) if client else []
    heading_row = upload.to_int(src.get("heading_row"), 1) or 1
    names, sheet = upload.sheets(data, src.get("sheet", ""))
    sd, error = upload.read(data, sheet, heading_row)
    headings = sd.headings if sd else []
    posted = bool(src.get("columns_posted"))
    columns = ({k: (src.get(f"col_{k}", "") if src.get(f"col_{k}", "") in headings else "") for k, _l in tl.TARGETS}
               if posted else tl.guess_columns(headings))
    action = request.POST.get("action", "") if request.method == "POST" else ""
    errors = []
    ctx = {"token": token, "file_name": name, "client": client, "sites": sites, "sheets": names, "sheet": sheet,
           "heading_row": heading_row, "headings": headings, "error": error if not action else "", "crumbs": CRUMBS,
           "targets": [{"key": k, "label": label, "value": columns.get(k, "")} for k, label in tl.TARGETS]}
    if action in ("resolve", "preview", "apply"):
        if sd is None:
            errors.append(error)
        missing = [label for k, label in tl.TARGETS if k in tl.REQUIRED and not columns.get(k)]
        if missing:
            errors.append(tl.NEEDS)
        if not sites:
            errors.append("Choose at least one site of the client.")
        if not errors:
            parsed = tl.parse(sd, columns)
            ctx.update(_resolve_ctx(request, client, parsed, src))
            if action in ("preview", "apply"):
                choices = _choices(request, client, parsed, src)
                preview = tl.build_preview(parsed, choices, sites)
                ctx.update(preview=preview, replace=bool(src.get("replace")))
                if action == "apply":
                    tl.save_choices(client.pk, parsed, choices)
                    counts = tl.apply(preview, bool(src.get("replace")))
                    upload.drop(request, token)
                    request.session["ri:task_result"] = {**counts, "left_out": len(preview.left_out),
                                                         "inactive": preview.inactive, "client": client.name}
                    return redirect("reference_import:task_result")
    ctx["errors"] = errors
    return render(request, "reference_import/task_lists.html", ctx)


def _resolve_ctx(request, client, parsed, src):
    frequencies = list(Frequency.objects.order_by("months"))
    posted = bool(src.get("resolve_posted"))
    freq_rows = []
    for i, text in enumerate(parsed.frequencies):
        if posted:
            pick = upload.to_int(src.get(f"freq_{i}"))
        else:
            found, saved = tl.saved_frequency(client.pk, text)
            pick = saved if found else tl.guess_frequency(text, frequencies)
        freq_rows.append({"i": i, "text": text, "pick": pick})
    type_rows = []
    for i, (sub, typ) in enumerate(parsed.pairs):
        options = tl.class_options(sub)
        if posted:
            ticked = {upload.to_int(v) for v in src.getlist(f"cls_{i}")}
        else:
            saved = tl.saved_classes(client.pk, sub, typ)
            ticked = saved if saved is not None else tl.preticked(typ, [c for _n, cl in options for c in cl])
        type_rows.append({"i": i, "subsystem": sub, "type": typ, "ticked": ticked,
                          "groups": [(n, [(c, c.pk in ticked) for c in cl]) for n, cl in options]})
    return {"resolving": True, "frequencies": frequencies, "freq_rows": freq_rows, "type_rows": type_rows}


def _choices(request, client, parsed, src):
    frequencies = list(Frequency.objects.order_by("months"))
    ids = {f.pk for f in frequencies}
    freq = {}
    for i, text in enumerate(parsed.frequencies):
        pick = upload.to_int(src.get(f"freq_{i}"))
        freq[tl.norm_space(text)] = pick if pick in ids else None
    valid = set(AssetClass.objects.values_list("pk", flat=True))
    classes = {}
    for i, (sub, typ) in enumerate(parsed.pairs):
        classes[(tl.norm_space(sub), tl.norm_space(typ))] = {
            v for v in (upload.to_int(x) for x in src.getlist(f"cls_{i}")) if v in valid}
    return tl.Choices(classes, freq)


def _upload_page(request):
    error, client_id = "", request.POST.get("client", "")
    if request.method == "POST":
        client = Client.objects.filter(pk=upload.to_int(client_id, 0)).first()
        sites = _sites(client.pk, request.POST.getlist("site")) if client else []
        if client is None:
            error = "Choose the client."
        elif not sites:
            error = "Choose at least one site of the client."
        else:
            error = upload.check(request.FILES.get("file"))
        if not error:
            token = upload.store(request, request.FILES["file"])
            query = "".join(f"&site={s.pk}" for s in sites)
            return redirect(f"{request.path}?t={token}&client={client.pk}{query}")
    return render(request, "reference_import/task_lists_upload.html", {
        "clients": Client.objects.filter(active=True).order_by("code"), "client_id": client_id,
        "sites": Site.objects.select_related("client").order_by("client__code", "code"),
        "picked": request.POST.getlist("site"), "error": error, "crumbs": CRUMBS})


@require_perm(PERM)
def task_result(request):
    result = request.session.get("ri:task_result")
    if not result:
        return redirect("reference_import:task_lists")
    return render(request, "reference_import/task_result.html", {"result": result, "crumbs": CRUMBS})
