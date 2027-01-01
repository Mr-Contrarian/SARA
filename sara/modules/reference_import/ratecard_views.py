"""The Import a rate card screen (stage 4c section 1): upload, map columns, resolve, preview, apply.

One form carries every choice, so each step posts everything again; nothing is written until Apply."""
from __future__ import annotations

from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from sara.core.models import AssetClass, Contract, Frequency
from sara.core.roles import require_perm

from . import ratecard as rc, upload
from .tasklists import norm_space

PERM = "pricing.add_rateline"
CRUMBS = [("Home", "/")]


def _contracts():
    return Contract.objects.select_related("client").order_by("client__code", "number", "name")


@require_perm(PERM)
@require_http_methods(["GET", "POST"])
def rate_card(request):
    token = request.GET.get("t", "")
    data, name = upload.load(request, token)
    if data is None:
        return _upload_page(request)
    src = request.POST if request.method == "POST" else request.GET
    contract = _contracts().filter(pk=upload.to_int(src.get("contract"), 0)).first()
    if contract is None:
        return redirect("reference_import:rate_card")
    client = contract.client
    heading_row = upload.to_int(src.get("heading_row"), 1) or 1
    names, sheet = upload.sheets(data, src.get("sheet", ""))
    sd, error = upload.read(data, sheet, heading_row)
    headings = sd.headings if sd else []
    posted = bool(src.get("columns_posted"))
    columns = ({k: (src.get(f"col_{k}", "") if src.get(f"col_{k}", "") in headings else "") for k, _l in rc.TARGETS}
               if posted else rc.guess_columns(headings, client.pk))
    action = request.POST.get("action", "") if request.method == "POST" else ""
    errors = []
    ctx = {"token": token, "file_name": name, "client": client, "contract": contract, "sheets": names, "sheet": sheet,
           "heading_row": heading_row, "headings": headings, "error": error if not action else "", "crumbs": CRUMBS,
           "targets": [{"key": k, "label": label, "value": columns.get(k, "")} for k, label in rc.TARGETS]}
    if action in ("resolve", "preview", "apply"):
        if sd is None:
            errors.append(error)
        if any(k in rc.REQUIRED and not columns.get(k) for k, _l in rc.TARGETS):
            errors.append(rc.NEEDS)
        if not errors:
            parsed = rc.parse(sd, columns)
            ctx.update(_resolve_ctx(client, parsed, src))
            if action in ("preview", "apply"):
                choices = _choices(parsed, src)
                preview = rc.build_preview(parsed, choices, contract.pk)
                replace = bool(src.get("replace"))
                ctx.update(preview=preview, replace=replace)
                if action == "apply":
                    rc.save_columns(client.pk, columns)
                    rc.save_choices(client.pk, parsed, choices)
                    counts = rc.apply(preview, contract.pk, replace)
                    upload.drop(request, token)
                    request.session["ri:rate_result"] = {**counts, "unreadable": len(preview.unreadable),
                                                         "contract": str(contract)}
                    return redirect("reference_import:rate_result")
    ctx["errors"] = errors
    return render(request, "reference_import/rate_card.html", ctx)


def _resolve_ctx(client, parsed, src):
    classes = list(AssetClass.objects.select_related("group").order_by("group__name", "name"))
    frequencies = list(Frequency.objects.order_by("months"))
    index = rc.class_index(client.pk)
    posted = bool(src.get("resolve_posted"))
    class_rows, freq_rows = [], []
    for i, text in enumerate(parsed.classes):
        if posted:
            pick = upload.to_int(src.get(f"cls_{i}"))
        else:
            found, saved = rc.saved_class(client.pk, text)
            pick = saved if found else rc.guess_class(text, index)
        class_rows.append({"i": i, "text": text, "pick": pick})
    for i, text in enumerate(parsed.frequencies):
        if posted:
            pick = upload.to_int(src.get(f"freq_{i}"))
        else:
            found, saved = rc.saved_frequency(client.pk, text)
            pick = saved if found else rc.guess_freq(text, frequencies)
        freq_rows.append({"i": i, "text": text, "pick": pick})
    return {"resolving": True, "all_classes": classes, "frequencies": frequencies,
            "class_rows": class_rows, "freq_rows": freq_rows}


def _choices(parsed, src):
    valid_c = set(AssetClass.objects.values_list("pk", flat=True))
    valid_f = set(Frequency.objects.values_list("pk", flat=True))
    classes = {}
    for i, text in enumerate(parsed.classes):
        pick = upload.to_int(src.get(f"cls_{i}"))
        classes[norm_space(text)] = pick if pick in valid_c else None
    freq = {}
    for i, text in enumerate(parsed.frequencies):
        pick = upload.to_int(src.get(f"freq_{i}"))
        freq[norm_space(text)] = pick if pick in valid_f else None
    return rc.Choices(classes, freq)


def _upload_page(request):
    error, contract_id = "", request.POST.get("contract", "")
    if request.method == "POST":
        contract = _contracts().filter(pk=upload.to_int(contract_id, 0)).first()
        if contract is None:
            error = "Choose the contract."
        else:
            error = upload.check(request.FILES.get("file"))
        if not error:
            token = upload.store(request, request.FILES["file"])
            return redirect(f"{request.path}?t={token}&contract={contract.pk}")
    return render(request, "reference_import/rate_card_upload.html", {
        "contracts": _contracts(), "contract_id": contract_id, "error": error, "crumbs": CRUMBS})


@require_perm(PERM)
def rate_result(request):
    result = request.session.get("ri:rate_result")
    if not result:
        return redirect("reference_import:rate_card")
    return render(request, "reference_import/rate_result.html", {"result": result, "crumbs": CRUMBS})
