"""Setup > Packages: export ticked sections, upload a file, preview per section, import with the choices (brief 2).

The uploaded file waits in a temporary file named by a token in the page address; nothing is written to SARA until
Import. Permission: `core.change_field` (Admin only, like the definitions a package carries).
"""
from __future__ import annotations

import re
import uuid

from django.contrib import messages
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods

from sara.core.packages import CLIENT, DEFINITIONS, PackageError
from sara.core.roles import require_perm

from . import engine
from . import format as fmt

PERM = "core.change_field"
TOKEN = re.compile(r"^[0-9a-f]{32}$")
CRUMBS = [("Home", "/")]


def _path(token):
    return f"packages/tmp/{token}.sarapack"


def _load(request, token):
    name = request.session.get(f"pk:{token}")
    if not TOKEN.match(token or "") or not name or not default_storage.exists(_path(token)):
        return None
    with default_storage.open(_path(token), "rb") as handle:
        return fmt.read(handle.read())


def _drop(request, token):
    if TOKEN.match(token or ""):
        default_storage.delete(_path(token))
    request.session.pop(f"pk:{token}", None)


def download(blob, name):
    resp = HttpResponse(blob, content_type="application/zip")
    resp["Content-Disposition"] = f'attachment; filename="{slugify(name) or "package"}.sarapack"'
    return resp


@require_perm(PERM)
@require_http_methods(["GET", "POST"])
def export(request):
    provs = [p for p in engine.providers().values() if p.layer == DEFINITIONS]
    error = ""
    if request.method == "POST":
        keys = [p.key for p in provs if request.POST.get(f"s_{p.key}")]
        name = request.POST.get("name", "").strip()
        if not keys:
            error = "Tick at least one section."
        elif not name:
            error = "Give the package a name."
        else:
            try:
                blob = engine.build(keys, name=name, description=request.POST.get("description", "").strip(),
                                    created_by=request.user.get_username())
            except PackageError as exc:
                error = str(exc)
            else:
                _, notes = engine.with_dependencies(keys)
                for added, needed_by in notes:
                    messages.info(request, f"Added '{added}' because '{needed_by}' needs it.")
                return download(blob, name)
    return render(request, "packages/export.html", {
        "sections": [(p, request.method != "POST" or bool(request.POST.get(f"s_{p.key}"))) for p in provs],
        "error": error, "posted": request.POST, "crumbs": CRUMBS, "crumb_here": "Export package"})


@require_perm(PERM)
@require_http_methods(["GET", "POST"])
def export_client(request):
    """One client's setup: the client layer sections ticked, with the definitions they refer to added."""
    from sara.core.models import Client

    provs = [p for p in engine.providers().values() if p.layer == CLIENT]
    clients = list(Client.objects.order_by("code"))
    chosen = request.POST.get("client") or request.GET.get("client", "")
    error = ""
    if request.method == "POST":
        keys = [p.key for p in provs if request.POST.get(f"s_{p.key}")]
        if not any(c.code == chosen for c in clients):
            error = "Choose a client."
        elif not keys:
            error = "Tick at least one section."
        else:
            try:
                blob = engine.build(keys, name=request.POST.get("name", "").strip() or f"{chosen} setup",
                                    description=request.POST.get("description", "").strip(), layer=CLIENT,
                                    scope={"client": chosen}, created_by=request.user.get_username())
            except PackageError as exc:
                error = str(exc)
            else:
                return download(blob, f"{chosen} setup")
    return render(request, "packages/export_client.html", {
        "sections": [(p, request.method != "POST" or bool(request.POST.get(f"s_{p.key}"))) for p in provs],
        "clients": clients, "chosen": chosen, "error": error, "posted": request.POST, "crumbs": CRUMBS,
        "crumb_here": "Export client setup"})


def _choices(post, summary):
    """{section: {row key: 'file'}} from the row selects and the per-section 'use the file for all clashes' tick."""
    out = {}
    for si, sec in enumerate(summary):
        chosen = {}
        if post.get(f"all_{si}") == "file":
            chosen["*"] = "file"
        for ri, row in enumerate(sec["rows"]):
            if post.get(f"c_{si}_{ri}") in ("file", "mine"):
                chosen[row["key"]] = post[f"c_{si}_{ri}"]
        out[sec["key"]] = chosen
    return out


@require_perm(PERM)
@require_http_methods(["GET", "POST"])
def import_package(request):
    token = request.GET.get("t", "")
    error = ""
    if request.method == "POST" and request.POST.get("action") == "upload":
        upload = request.FILES.get("file")
        if upload is None:
            error = "Choose a .sarapack file."
        else:
            try:
                fmt.read(upload.read())
                upload.seek(0)
            except PackageError as exc:
                error = str(exc)
            else:
                token = uuid.uuid4().hex
                default_storage.save(_path(token), ContentFile(upload.read()))
                request.session[f"pk:{token}"] = upload.name
                return redirect(f"{request.path}?t={token}")
    package = _load(request, token) if token else None
    ctx = {"error": error, "crumbs": CRUMBS, "crumb_here": "Import package", "token": token}
    if package is None:
        return render(request, "packages/import.html", {**ctx, "step": "upload"})
    summary = engine.preview(package)
    if request.method == "POST" and request.POST.get("action") == "import":
        selected = [s["key"] for i, s in enumerate(summary) if request.POST.get(f"s_{i}")]
        try:
            results = engine.apply(package, selected, _choices(request.POST, summary), user=request.user)
        except PackageError as exc:
            ctx["error"] = str(exc)
        else:
            _drop(request, token)
            messages.success(request, "Package imported.")
            return render(request, "packages/import.html", {**ctx, "step": "done", "results": results})
    return render(request, "packages/import.html", {
        **ctx, "step": "preview", "package": package.manifest, "summary": list(enumerate(summary)),
        "unknown": [s for s in summary if not s["known"]]})
