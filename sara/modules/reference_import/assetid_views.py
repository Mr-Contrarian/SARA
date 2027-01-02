"""The Import client asset IDs screen (stage 4c-2 section 2): upload, map columns, preview, apply.

One form carries every choice, so each step posts everything again; nothing is written until Apply."""
from __future__ import annotations

from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from sara.core.models import Client, Site
from sara.core.roles import require_perm

from . import assetids as ai, upload

PERM = "core.change_asset"
CRUMBS = [("Home", "/")]
SHOW = 1000  # preview rows listed per bucket; the counts always cover every row


@require_perm(PERM)
@require_http_methods(["GET", "POST"])
def asset_ids(request):
    token = request.GET.get("t", "")
    data, name = upload.load(request, token)
    if data is None:
        return _upload_page(request)
    src = request.POST if request.method == "POST" else request.GET
    client = Client.objects.filter(pk=upload.to_int(src.get("client"), 0)).first()
    if client is None:
        return redirect("reference_import:asset_ids")
    sites = list(Site.objects.filter(client=client).order_by("code"))
    site_id = upload.to_int(src.get("site"), 0) or None
    if site_id not in {s.pk for s in sites}:
        site_id = None
    heading_row = upload.to_int(src.get("heading_row"), 1) or 1
    names, sheet = upload.sheets(data, src.get("sheet", ""))
    sd, error = upload.read(data, sheet, heading_row)
    headings = sd.headings if sd else []
    posted = bool(src.get("columns_posted"))
    columns = ({k: (src.get(f"col_{k}", "") if src.get(f"col_{k}", "") in headings else "") for k, _l in ai.TARGETS}
               if posted else ai.guess_columns(headings, client.pk))
    action = request.POST.get("action", "") if request.method == "POST" else ""
    errors = []
    ctx = {"token": token, "file_name": name, "client": client, "sites": sites, "site_id": site_id, "sheets": names,
           "sheet": sheet, "heading_row": heading_row, "headings": headings, "error": error if not action else "",
           "crumbs": CRUMBS, "targets": [{"key": k, "label": label, "value": columns.get(k, "")}
                                         for k, label in ai.TARGETS]}
    if action in ("preview", "apply"):
        if sd is None:
            errors.append(error)
        problem = ai.mapping_problem(columns, site_id)
        if problem:
            errors.append(problem)
        if not errors:
            preview = ai.build_preview(ai.parse(sd, columns), client.pk, site_id)
            ticked = {upload.to_int(v, 0) for v in request.POST.getlist("change")}
            ctx.update(preview=preview, ticked=ticked,
                       groups=[(key, label, len(preview.bucket(key)), preview.bucket(key)[:SHOW])
                               for key, label in ai.BUCKETS])
            if action == "apply":
                try:
                    counts = ai.apply(preview, client.pk, ticked)
                except ValidationError as exc:
                    errors.append(exc.messages[0])
                else:
                    ai.save_columns(client.pk, columns)
                    upload.drop(request, token)
                    request.session["ri:asset_id_result"] = {**counts, "client": str(client)}
                    return redirect("reference_import:asset_id_result")
    ctx["errors"] = errors
    return render(request, "reference_import/asset_ids.html", ctx)


def _upload_page(request):
    error, client_id = "", request.POST.get("client", "")
    clients = Client.objects.order_by("code")
    if request.method == "POST":
        client = clients.filter(pk=upload.to_int(client_id, 0)).first()
        if client is None:
            error = "Choose the client."
        else:
            error = upload.check(request.FILES.get("file"))
        if not error:
            token = upload.store(request, request.FILES["file"])
            return redirect(f"{request.path}?t={token}&client={client.pk}")
    return render(request, "reference_import/asset_ids_upload.html", {
        "clients": clients, "client_id": client_id, "error": error, "crumbs": CRUMBS})


@require_perm(PERM)
def asset_id_result(request):
    result = request.session.get("ri:asset_id_result")
    if not result:
        return redirect("reference_import:asset_ids")
    return render(request, "reference_import/asset_id_result.html", {"result": result, "crumbs": CRUMBS})
