"""Screens of the reference sheet import: classification sheet (brief 1) and task lists (brief 2)."""
from __future__ import annotations

from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from sara.core.models import Client
from sara.core.roles import require_perm

from . import classification as cl, upload

CLASS_CHANGE = "core.change_clientclasscode"
CRUMBS = [("Home", "/")]


def _clients():
    return Client.objects.filter(active=True).order_by("code")


def _source(request):
    return request.POST if request.method == "POST" else request.GET


@require_perm(CLASS_CHANGE)
@require_http_methods(["GET", "POST"])
def classification(request):
    token = request.GET.get("t", "")
    data, name = upload.load(request, token)
    if data is None:
        return _classification_upload(request)
    src = _source(request)
    client = Client.objects.filter(pk=upload.to_int(src.get("client"), 0)).first()
    heading_row = upload.to_int(src.get("heading_row"), 1) or 1
    sheets, sheet = upload.sheets(data, src.get("sheet", ""))
    sd, error = upload.read(data, sheet, heading_row)
    headings = sd.headings if sd else []
    if src.get("columns_posted"):
        columns = {key: src.get(f"col_{key}", "") for key, *_ in cl.TARGETS}
        columns = {k: (v if v in headings else "") for k, v in columns.items()}
    else:
        columns = cl.guess_columns(headings)
    errors, preview = [], None
    action = request.POST.get("action", "") if request.method == "POST" else ""
    if action in ("preview", "apply"):
        if client is None:
            errors.append("Choose the client.")
        if not columns.get("code"):
            errors.append(cl.NEEDS_CODE)
        if sd is None:
            errors.append(error)
        if not errors:
            preview = cl.build_preview(client.pk, sd, columns)
            if action == "apply":
                result = cl.apply(preview)
                upload.drop(request, token)
                request.session["ri:classification_result"] = {"client": client.name, **result}
                return redirect("reference_import:classification_result")
    return render(request, "reference_import/classification.html", {
        "token": token, "file_name": name, "clients": _clients(), "client": client, "sheets": sheets, "sheet": sheet,
        "heading_row": heading_row, "headings": headings, "error": error if action == "" else "", "errors": errors,
        "targets": [{"key": k, "label": label, "value": columns.get(k, "")} for k, label, *_ in cl.TARGETS],
        "preview": preview, "crumbs": CRUMBS})


def _classification_upload(request):
    error, client_id = "", request.POST.get("client", "")
    if request.method == "POST":
        client = Client.objects.filter(pk=upload.to_int(client_id, 0)).first()
        error = "Choose the client." if client is None else upload.check(request.FILES.get("file"))
        if not error:
            token = upload.store(request, request.FILES["file"])
            return redirect(f"{request.path}?t={token}&client={client.pk}")
    return render(request, "reference_import/classification_upload.html", {
        "clients": _clients(), "client_id": client_id, "error": error, "crumbs": CRUMBS})


@require_perm(CLASS_CHANGE)
def classification_result(request):
    result = request.session.get("ri:classification_result")
    if not result:
        return redirect("reference_import:classification")
    return render(request, "reference_import/classification_result.html", {"result": result, "crumbs": CRUMBS})
